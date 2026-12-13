"""列出聊天文件數量。只有指定完全相符的 --confirm 才清空。詳見 infra/README.md。"""

import argparse
import asyncio
import os
import re

from google.cloud import firestore
from google.cloud.firestore_v1.field_path import FieldPath

TARGETS = {
    "emulator": ("demo-chat-reset", "(default)"),
    "staging": ("nthusa-chatbot", "(default)"),
    "prod": ("nthusa-chatbot", "prod"),
}
# 不清除 modules、usageStats、其他服務或 Auth0 帳號。
COLLECTIONS = (
    "identityLookup",
    "conversations",
    "users",
    "quotaCarryover",
    "guestSessions",
    "guestBudgets",
)


async def inventory(db):
    counts = {}
    for name in COLLECTIONS:
        counts[name] = await _count_collection(db.collection(name))
    return counts


async def _count_collection(collection):
    count = 0
    async for _ in collection.select([FieldPath.document_id()]).stream():
        count += 1
    # list_documents includes missing parent documents when they own subcollections.
    async for document in collection.list_documents():
        async for subcollection in document.collections():
            count += await _count_collection(subcollection)
    return count


async def run(target: str, confirm: str | None):
    project, database = TARGETS[target]
    emulator = os.getenv("FIRESTORE_EMULATOR_HOST", "")
    if target == "emulator":
        if not re.fullmatch(r"(127\.0\.0\.1|localhost):[0-9]+", emulator):
            raise SystemExit("Local FIRESTORE_EMULATOR_HOST required")
    elif emulator:
        raise SystemExit("Unset FIRESTORE_EMULATOR_HOST before selecting a cloud database")
    expected = f"{project}/{database}"
    if confirm is not None and confirm != expected:
        raise SystemExit("Confirmation does not match the selected database")
    db = firestore.AsyncClient(project=project, database=database)
    try:
        print(target, expected, await inventory(db))
        if confirm is None:
            print("Dry run only. No documents deleted.")
            return
        for name in COLLECTIONS:
            await db.recursive_delete(db.collection(name))
        remaining = await inventory(db)
        print("Remaining", remaining)
        if any(remaining.values()):
            raise SystemExit("Incomplete cleanup. Stop writes and retry.")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=TARGETS)
    parser.add_argument("--confirm", help="PROJECT/DATABASE (irreversible)")
    args = parser.parse_args()
    try:
        asyncio.run(run(args.target, args.confirm))
    except Exception as error:
        raise SystemExit(f"Cleanup failed: {type(error).__name__}") from None
