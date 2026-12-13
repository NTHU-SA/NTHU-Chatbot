"""訪客文件的生命週期與跨 Cloud Run 實例的並行保護。"""

from datetime import timedelta

from google.api_core.exceptions import Aborted, FailedPrecondition, NotFound
from google.cloud import firestore
from pydantic import TypeAdapter

from src.application.services.chat_store import now_utc
from src.application.services.guest_store import GuestSession

SESSION = TypeAdapter(GuestSession)


class FirestoreGuestStore:
    def __init__(self, db: firestore.AsyncClient):
        self.db = db
        self.sessions = db.collection("guestSessions")

    async def create(self, key, session, daily_limit):
        now = now_utc()
        budget = self.db.collection("guestBudgets").document(now.date().isoformat())

        @firestore.async_transactional
        async def issue(transaction):
            current = (await budget.get(transaction=transaction)).to_dict() or {}
            if current.get("count", 0) >= daily_limit:
                return False
            transaction.set(
                budget, {"count": firestore.Increment(1), "expiresAt": now + timedelta(days=2)}
            )
            transaction.create(self.sessions.document(key), SESSION.dump_python(session))
            return True

        return await issue(self.db.transaction())

    @staticmethod
    def _read(snapshot):
        data = snapshot.to_dict()
        if not data or data["expiresAt"] <= now_utc():
            return None
        return SESSION.validate_python(data)

    async def get(self, key):
        return self._read(await self.sessions.document(key).get())

    async def replace(self, key, before, after):
        ref = self.sessions.document(key)
        try:
            snapshot = await ref.get()
            if self._read(snapshot) != before:
                return False
            await ref.update(
                SESSION.dump_python(after),
                option=self.db.write_option(last_update_time=snapshot.update_time),
            )
        except Aborted, FailedPrecondition, NotFound:
            return False
        return True

    async def delete(self, key):
        await self.sessions.document(key).delete()
