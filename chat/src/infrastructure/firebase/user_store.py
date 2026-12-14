"""
Firestore 使用者與外部身分儲存。

資料結構（欄位名稱依 firebase.spec）：
  identityLookup/{sha256(provider:id)}      userId / provider / createdAt（只有 LINE 這類綁定的外部身分）
  quotaCarryover/{sha256(provider:id)}      day / count / expiresAt（TTL）：刪除帳號時保留當日用量，防止重建帳號繞過上限
  users/{uid}                               uid 是 Auth0 主帳號的完整 user_id
                                            status / displayName / pictureUrl / createdAt / updatedAt /
                                            lastActiveAt / lastConversationId / conversationCount
                                            （刪除後只剩墓碑：status=deleted / deletedAt / expiresAt（TTL））
  users/{uid}/identities/{provider}         provider / providerUserId / linkedAt / lastLoginAt /
                                            updatedAt / metadata{provider 專屬欄位}（nthusa、line）
  users/{uid}/auditLog/{id}                 action / provider / at / expiresAt（TTL）
  users/{uid}/moduleStates/onboarding       state / updatedAt
  users/{uid}/usage/{YYYY-MM-DD}            count / expiresAt（TTL）
  users/{uid}/consents/{type}_v{version}    type / version / status / acceptedAt / source
  users/{uid}/preferences/{key}             value / source(user|assistant) / updatedAt（nickname、department）
  users/{uid}/memory/{m00…m19}              type / value / sourceConversationId / createdAt / updatedAt

瀏覽器永遠不直接碰 Firestore（rules 全部拒絕），這裡以 Admin SDK / ADC 存取。
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from google.api_core.exceptions import (
    AlreadyExists,
    Conflict,
    FailedPrecondition,
    NotFound,
)
from google.cloud import firestore

from src.application.models.identity import (
    ACTIVE,
    DELETED,
    DELETING,
    REUSE_AFTER_DELETION,
    AccountDisabledError,
    DeletionIncompleteError,
    Principal,
    VerifiedIdentity,
    consent_doc_id,
    lookup_key,
)
from src.application.models.profile import (
    MAX_MEMORIES,
    ONBOARDING_MODULE,
    MemoryItem,
    MemoryLimitError,
    Profile,
)
from src.application.services.chat_store import new_id, now_utc

TRANSACTION_ATTEMPTS = 10
USAGE_RETENTION = timedelta(days=8)
AUDIT_RETENTION = timedelta(days=365)
# 墓碑要比 IdentityService 的對應快取（60 秒）與單次請求的時限活得久
TOMBSTONE_RETENTION = timedelta(days=1)
# 刪除帳號後，當日 AI 用量以雜湊後的外部身分保留到隔天（不含任何其他資料）
CARRYOVER_RETENTION = timedelta(days=2)
# BulkWriter 個別刪除的重試用盡時不會拋出例外，所以刪完要再列一次，必要時重刪
DELETE_ATTEMPTS = 3


class FirestoreUserStore:
    def __init__(
        self, db: firestore.AsyncClient, reuse_after_deletion: timedelta = REUSE_AFTER_DELETION
    ):
        self._db = db
        self._reuse_after_deletion = reuse_after_deletion

    # -- refs --
    def _user(self, user_id: str):
        return self._db.collection("users").document(user_id)

    def _identity(self, user_id: str, provider: str):
        return self._user(user_id).collection("identities").document(provider)

    def _lookup(self, provider: str, provider_user_id: str):
        return self._db.collection("identityLookup").document(
            lookup_key(provider, provider_user_id)
        )

    def _carryover(self, key: str):
        return self._db.collection("quotaCarryover").document(key)

    def _usage(self, user_id: str, day: str):
        return self._user(user_id).collection("usage").document(day)

    def _audit(self, user_id: str):
        return self._user(user_id).collection("auditLog").document(new_id())

    @staticmethod
    def _identity_payload(provider: str, provider_user_id: str) -> dict:
        return {
            "provider": provider,
            "providerUserId": provider_user_id,
            "linkedAt": firestore.SERVER_TIMESTAMP,
            "lastLoginAt": firestore.SERVER_TIMESTAMP,
            "updatedAt": firestore.SERVER_TIMESTAMP,
            "metadata": {},
        }

    def _audit_payload(self, action: str, provider: str | None = None, **extra) -> dict:
        payload = {
            "action": action,
            "at": firestore.SERVER_TIMESTAMP,
            "expiresAt": now_utc() + AUDIT_RETENTION,
            **extra,
        }
        if provider is not None:
            payload["provider"] = provider
        return payload

    # -- resolve --
    async def get_or_create_user(self, identity: VerifiedIdentity) -> bool:
        user_id = identity.provider_user_id
        user = self._user(user_id)
        snapshot = await user.get(field_paths=["status", "deletedAt"])
        tombstone = None
        if snapshot.exists:
            data = snapshot.to_dict() or {}
            status = data.get("status", ACTIVE)
            if status != DELETED:
                if status != ACTIVE:
                    raise AccountDisabledError(user_id, status)
                return False
            deleted_at = data.get("deletedAt")
            if deleted_at is None or now_utc() - deleted_at < self._reuse_after_deletion:
                raise AccountDisabledError(user_id, DELETED)
            tombstone = snapshot
        try:
            await self._create(identity, tombstone)
        except AlreadyExists, Conflict, FailedPrecondition, NotFound:
            # 另一個請求剛好同時建立了同一個 user（沿用它），或墓碑剛好被 TTL 刪掉（重新建立）
            if await self.get_status(user_id) is None:
                await self._create(identity, None)
                return True
            await self._ensure_active(user_id)
            return False
        return True

    async def _create(self, identity: VerifiedIdentity, tombstone) -> None:
        """
        一次原子 batch 寫入 user 與它的 NTHUSA identity。

        沒有文件時用 `create()`、取代墓碑時以墓碑的 update_time 為前提更新：並行的請求只有一個會成功，
        其他的失敗後讀回既有的 user。不用「先讀再寫」的交易：同一個 user 的並行請求會互卡讀鎖升級。
        """
        user_id = identity.provider_user_id
        user = self._user(user_id)
        payload = {
            "status": ACTIVE,
            "displayName": identity.display_name,
            "pictureUrl": identity.picture_url,
            "createdAt": firestore.SERVER_TIMESTAMP,
            "updatedAt": firestore.SERVER_TIMESTAMP,
            "lastActiveAt": firestore.SERVER_TIMESTAMP,
            "conversationCount": 0,
        }
        batch = self._db.batch()
        if tombstone is None:
            batch.create(user, payload)
        else:
            # 墓碑的 deletedAt / expiresAt（TTL）一併清掉
            payload.update(deletedAt=firestore.DELETE_FIELD, expiresAt=firestore.DELETE_FIELD)
            batch.update(
                user, payload, option=self._db.write_option(last_update_time=tombstone.update_time)
            )
        batch.set(
            self._identity(user_id, identity.provider),
            self._identity_payload(identity.provider, user_id),
        )
        # 同一個 NTHUSA ID 今天刪除過帳號：沿用當天已用的額度
        carried = await self._carryover(lookup_key(identity.provider, user_id)).get()
        today = now_utc()
        data = carried.to_dict() or {}
        if carried.exists and data.get("day") == today.strftime("%Y-%m-%d"):
            batch.set(
                self._usage(user_id, data["day"]),
                {"count": int(data.get("count", 0)), "expiresAt": today + USAGE_RETENTION},
            )
        await batch.commit()

    async def _ensure_active(self, user_id: str) -> None:
        status = await self.get_status(user_id)
        if status != ACTIVE:
            raise AccountDisabledError(user_id, status)

    async def get_status(self, user_id: str) -> str | None:
        snapshot = await self._user(user_id).get(field_paths=["status"])
        if not snapshot.exists:
            return None
        return (snapshot.to_dict() or {}).get("status", "active")

    # -- linked identities --
    async def find_user(self, identity: VerifiedIdentity) -> str | None:
        snapshot = await self._lookup(identity.provider, identity.provider_user_id).get()
        if not snapshot.exists:
            return None
        user_id = snapshot.get("userId")
        return user_id if await self.get_status(user_id) not in (None, DELETED) else None

    async def sync_identity(
        self, user_id: str, provider: str, identity: VerifiedIdentity | None
    ) -> str | None:
        user = self._user(user_id)
        identity_ref = self._identity(user_id, provider)
        new_id = identity.provider_user_id if identity else None
        lookup = self._lookup(provider, new_id) if new_id else None

        @firestore.async_transactional
        async def sync(transaction) -> str | None:
            # 交易內必須先讀完再寫
            user_snapshot = await user.get(transaction=transaction)
            own = await identity_ref.get(transaction=transaction)
            status = (user_snapshot.to_dict() or {}).get("status") if user_snapshot.exists else None
            if status != ACTIVE:
                raise AccountDisabledError(user_id, status)
            own_id = (own.to_dict() or {}).get("providerUserId") if own.exists else None
            # 這個 user 原本連結的同 provider 身分：移除它指向自己的 lookup
            stale_lookup = None
            if own_id and own_id != new_id:
                candidate = self._lookup(provider, own_id)
                snapshot = await candidate.get(transaction=transaction)
                if snapshot.exists and snapshot.get("userId") == user_id:
                    stale_lookup = candidate
            previous = previous_ref = previous_snapshot = None
            if lookup is not None:
                lookup_snapshot = await lookup.get(transaction=transaction)
                previous = lookup_snapshot.get("userId") if lookup_snapshot.exists else None
                if previous == user_id and own_id == new_id:
                    # 補齊既有綁定，不重設 linkedAt 或重複寫入 auditLog。
                    if own.to_dict().get("linked_nthusa_id") != user_id:
                        transaction.update(identity_ref, {"linked_nthusa_id": user_id})
                    return None
                if previous == user_id:
                    previous = None
                if previous:
                    previous_ref = self._identity(previous, provider)
                    previous_snapshot = await previous_ref.get(transaction=transaction)

            if stale_lookup is not None:
                transaction.delete(stale_lookup)
            if lookup is None:
                if own.exists:
                    transaction.delete(identity_ref)
                    transaction.create(
                        self._audit(user_id), self._audit_payload("unlink", provider)
                    )
                return None
            if (
                previous_snapshot is not None
                and previous_snapshot.exists
                and previous_snapshot.get("providerUserId") == new_id
            ):
                transaction.delete(previous_ref)
                transaction.create(self._audit(previous), self._audit_payload("unlink", provider))
            transaction.set(
                lookup,
                {"userId": user_id, "provider": provider, "createdAt": firestore.SERVER_TIMESTAMP},
            )
            transaction.set(
                identity_ref,
                {**self._identity_payload(provider, new_id), "linked_nthusa_id": user_id},
            )
            transaction.create(self._audit(user_id), self._audit_payload("link", provider))
            return previous

        return await sync(self._db.transaction(max_attempts=TRANSACTION_ATTEMPTS))

    # -- activity --
    async def _undo_if_deleted(self, user_id: str, *refs, user_fields=()) -> bool:
        """
        寫入後確認帳號沒有被刪除；已刪除（墓碑）時撤銷剛寫入的文件與 user 欄位，回傳 False。

        刪除流程是：status=deleting → 清資料 → 寫墓碑（status=deleted）→ 再清一次（見 `delete_user`）。
        寫入若在墓碑之前完成，最後那次清除會刪掉它；在墓碑之後完成，這裡會讀到 deleted 並自己撤銷。
        兩種順序都不會留下資料，也不需要交易鎖。
        """
        if await self.get_status(user_id) != DELETED:
            return True
        batch = self._db.batch()
        for reference in refs:
            batch.delete(reference)
        if user_fields:
            batch.update(
                self._user(user_id), {field: firestore.DELETE_FIELD for field in user_fields}
            )
        await batch.commit()
        return False

    async def touch_activity(self, user_id: str) -> None:
        await self._user(user_id).set({"lastActiveAt": firestore.SERVER_TIMESTAMP}, merge=True)
        await self._undo_if_deleted(user_id, user_fields=("lastActiveAt",))

    async def record_login(self, user: Principal, metadata: dict | None = None) -> None:
        """LIFF 頁面開啟時更新顯示資料與登入時間；顯示資料只採用驗證過的 claims。"""
        batch = self._db.batch()
        batch.set(
            self._user(user.user_id),
            {
                "displayName": user.display_name,
                "pictureUrl": user.picture_url,
                "updatedAt": firestore.SERVER_TIMESTAMP,
                "lastActiveAt": firestore.SERVER_TIMESTAMP,
            },
            merge=True,
        )
        identity_update = {
            "lastLoginAt": firestore.SERVER_TIMESTAMP,
            "updatedAt": firestore.SERVER_TIMESTAMP,
            "metadata": {
                "displayName": user.display_name,
                "pictureUrl": user.picture_url,
                **(metadata or {}),
            },
        }
        batch.set(self._identity(user.user_id, user.provider), identity_update, merge=True)
        await batch.commit()
        await self._undo_if_deleted(
            user.user_id,
            self._identity(user.user_id, user.provider),
            user_fields=("displayName", "pictureUrl", "lastActiveAt", "updatedAt"),
        )

    # -- quota --
    async def consume_daily_quota(self, user_id: str, limit: int) -> bool:
        """
        伺服器端原子遞增後讀回比較：不用交易鎖，尖峰時不會因競爭失敗。

        在邊界上同時到達的兩個請求可能都被拒絕，但絕不會都被允許。
        每天一份文件（取代原本無限長大的 usage map），`expiresAt` 由 TTL 自動清除。
        """
        now = now_utc()
        reference = self._user(user_id).collection("usage").document(now.strftime("%Y-%m-%d"))
        await reference.set(
            {"count": firestore.Increment(1), "expiresAt": now + USAGE_RETENTION},
            merge=True,
        )
        if not await self._undo_if_deleted(user_id, reference):
            return False
        snapshot = await reference.get(field_paths=["count"])
        return (snapshot.to_dict() or {}).get("count", 0) <= limit

    # -- consent --
    async def has_consent(self, user_id: str, consent_type: str, version: str) -> bool:
        snapshot = await (
            self._user(user_id)
            .collection("consents")
            .document(consent_doc_id(consent_type, version))
            .get(field_paths=["status"])
        )
        return snapshot.exists and (snapshot.to_dict() or {}).get("status") == "accepted"

    async def set_consent(self, user_id, consent_type, version, source) -> None:
        doc_id = consent_doc_id(consent_type, version)
        payload = {
            "type": consent_type,
            "version": version,
            "status": "accepted",
            "source": source,
            "acceptedAt": firestore.SERVER_TIMESTAMP,
        }
        consent = self._user(user_id).collection("consents").document(doc_id)
        audit = self._audit(user_id)
        batch = self._db.batch()
        batch.set(consent, payload, merge=True)
        batch.create(audit, self._audit_payload("consent", document=doc_id))
        await batch.commit()
        await self._undo_if_deleted(user_id, consent, audit)

    # -- personalisation --
    async def get_profile(self, user_id: str) -> Profile:
        user = self._user(user_id)
        prefs, memories, onboarding = await asyncio.gather(
            _collect(user.collection("preferences").stream()),
            _collect(user.collection("memory").order_by("createdAt").limit(MAX_MEMORIES).stream()),
            user.collection("moduleStates").document(ONBOARDING_MODULE).get(),
        )
        values = {doc.id: (doc.to_dict() or {}).get("value") for doc in prefs}
        return Profile(
            nickname=values.get("nickname"),
            department=values.get("department"),
            memories=[
                MemoryItem(
                    id=doc.id,
                    value=(doc.to_dict() or {}).get("value", ""),
                    created_at=(doc.to_dict() or {}).get("createdAt"),
                )
                for doc in memories
            ],
            onboarding=(onboarding.to_dict() or {}).get("state") if onboarding.exists else None,
        )

    async def set_preference(self, user_id, key, value, source) -> None:
        reference = self._user(user_id).collection("preferences").document(key)
        await reference.set(
            {"value": value, "source": source, "updatedAt": firestore.SERVER_TIMESTAMP}
        )
        await self._undo_if_deleted(user_id, reference)

    async def set_preferences(self, user_id, values, source) -> None:
        """一次寫入多項偏好（值為 None 代表清除），全部成功或全部不變。"""
        collection = self._user(user_id).collection("preferences")
        batch = self._db.batch()
        written = []
        for key, value in values.items():
            reference = collection.document(key)
            if value is None:
                batch.delete(reference)
            else:
                batch.set(
                    reference,
                    {"value": value, "source": source, "updatedAt": firestore.SERVER_TIMESTAMP},
                )
                written.append(reference)
        await batch.commit()
        await self._undo_if_deleted(user_id, *written)

    async def delete_preference(self, user_id, key) -> None:
        await self._user(user_id).collection("preferences").document(key).delete()

    async def add_memory(self, user_id, value, source_conversation_id=None) -> MemoryItem:
        """
        每則記憶占一個固定的格子（文件 ID `m00`…`m19`），以 `create()` 搶空格。

        「先數再寫」在並行時會超過上限；格子是有限的，`create()` 搶輸就換下一格，
        所以不需要交易也絕不會超過 MAX_MEMORIES。
        """
        collection = self._user(user_id).collection("memory")
        taken = {reference.id async for reference in collection.list_documents()}
        now = now_utc()
        payload = {
            "type": "fact",
            "value": value,
            "sourceConversationId": source_conversation_id,
            "createdAt": now,
            "updatedAt": now,
        }
        for slot in memory_slots():
            if slot in taken:
                continue
            reference = collection.document(slot)
            try:
                await reference.create(payload)
            except AlreadyExists, Conflict:
                continue
            if not await self._undo_if_deleted(user_id, reference):
                raise AccountDisabledError(user_id, DELETED)
            return MemoryItem(id=slot, value=value, created_at=now)
        raise MemoryLimitError(user_id)

    async def delete_memory(self, user_id, memory_id) -> bool:
        reference = self._user(user_id).collection("memory").document(memory_id)
        if not (await reference.get()).exists:
            return False
        await reference.delete()
        return True

    async def set_onboarding(self, user_id, state) -> None:
        reference = self._user(user_id).collection("moduleStates").document(ONBOARDING_MODULE)
        await reference.set({"state": state, "updatedAt": firestore.SERVER_TIMESTAMP}, merge=True)
        await self._undo_if_deleted(user_id, reference)

    # -- deletion --
    async def begin_deletion(self, user_id: str) -> None:
        """
        標記 `status=deleting`：之後的請求（其他實例在狀態快取過期後）只能再呼叫刪除。

        刪除失敗時帳號停在這個狀態、外部身分對應也還在，使用者可以再按一次刪除。
        """
        await self._user(user_id).set(
            {"status": DELETING, "updatedAt": firestore.SERVER_TIMESTAMP}, merge=True
        )

    async def delete_user(self, user_id: str) -> None:
        """
        刪除 user 的所有資料（呼叫前先 `begin_deletion`，對話由 ChatStore 另外刪除）。

        1. 清除外部身分以外的所有子集合，並確認真的清空；
        2. 同一個 batch 刪除外部身分與它的 lookup：webhook 不再對到這個 user；
        3. user 文件換成保留原主鍵、只含狀態與時間的墓碑（status=deleted，TTL 自動消失）：REUSE_AFTER_DELETION 之後
           同一個 NTHUSA ID 再登入，會在同一個 key 重建全新的 user；
        4. 再清一次：墓碑之前還在進行的寫入會在這裡被刪掉，之後的寫入會自己撤銷（`_undo_if_deleted`）。
        任何一步沒清乾淨就拋出 DeletionIncompleteError。
        """
        user = self._user(user_id)
        await self._carry_over_quota(user_id)
        await self._wipe(user, keep=("identities",))
        await self._delete_identities(user_id)
        await user.set(
            {
                "status": DELETED,
                "deletedAt": firestore.SERVER_TIMESTAMP,
                "expiresAt": now_utc() + TOMBSTONE_RETENTION,
            }
        )
        await self._wipe(user)

    async def _carry_over_quota(self, user_id: str) -> None:
        """
        把當日 AI 用量記到 `quotaCarryover/{lookup key}`，同一個外部身分重建帳號時沿用。

        否則「刪除資料 → 重新同意」就能無限重置每日額度。只存雜湊後的身分、日期與次數，
        TTL 兩天後自動刪除；重試刪除時取較大值，不會因為第一次已清掉 usage 而歸零。
        """
        day = now_utc().strftime("%Y-%m-%d")
        usage = await self._usage(user_id, day).get(field_paths=["count"])
        count = int((usage.to_dict() or {}).get("count", 0)) if usage.exists else 0
        if count <= 0:
            return
        async for doc in self._user(user_id).collection("identities").stream():
            data = doc.to_dict() or {}
            if not (data.get("provider") and data.get("providerUserId")):
                continue
            reference = self._carryover(lookup_key(data["provider"], data["providerUserId"]))
            existing = (await reference.get()).to_dict() or {}
            if existing.get("day") == day and int(existing.get("count", 0)) >= count:
                continue
            await reference.set(
                {"day": day, "count": count, "expiresAt": now_utc() + CARRYOVER_RETENTION}
            )

    async def _delete_identities(self, user_id: str) -> None:
        batch = self._db.batch()
        async for doc in self._user(user_id).collection("identities").stream():
            data = doc.to_dict() or {}
            if data.get("provider") and data.get("providerUserId"):
                lookup = self._lookup(data["provider"], data["providerUserId"])
                snapshot = await lookup.get()
                # 只刪指向自己的 lookup
                if snapshot.exists and snapshot.get("userId") == user_id:
                    batch.delete(
                        lookup, option=self._db.write_option(last_update_time=snapshot.update_time)
                    )
            batch.delete(doc.reference)
        try:
            await batch.commit()
        except FailedPrecondition, NotFound, Conflict:
            raise DeletionIncompleteError(user_id) from None

    async def _wipe(self, user, keep: tuple[str, ...] = ()) -> None:
        """遞迴刪除 user 文件底下的子集合（`keep` 除外），刪完重新列出確認，最多重試 DELETE_ATTEMPTS 次。"""
        for attempt in range(DELETE_ATTEMPTS + 1):
            remaining = [c async for c in user.collections() if c.id not in keep]
            if not remaining:
                return
            if attempt == DELETE_ATTEMPTS:
                break
            for collection in remaining:
                await self._db.recursive_delete(collection)
        raise DeletionIncompleteError(user.id)


def memory_slots() -> list[str]:
    return [f"m{index:02d}" for index in range(MAX_MEMORIES)]


async def _collect(stream) -> list:
    return [doc async for doc in stream]
