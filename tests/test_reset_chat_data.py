import pytest
from google.cloud import firestore

from scripts.reset_chat_data import run


async def test_confirmation_is_database_specific(monkeypatch):
    monkeypatch.delenv("FIRESTORE_EMULATOR_HOST", raising=False)
    with pytest.raises(SystemExit, match="Confirmation"):
        await run("prod", "nthusa-chatbot/(default)")
    with pytest.raises(SystemExit, match="Local"):
        await run("emulator", None)


@pytest.mark.firestore
async def test_cleanup_dry_run_then_remove_only_chat_data():
    db = firestore.AsyncClient(project="demo-chat-reset")
    try:
        orphan = db.document("conversations/old/messages/test")
        account = db.document("users/old")
        module = db.document("modules/test")
        for ref in [orphan, account, module]:
            await ref.set({"test": True})
        await run("emulator", None)
        assert (await orphan.get()).exists and (await account.get()).exists
        await run("emulator", "demo-chat-reset/(default)")
        assert not (await orphan.get()).exists and not (await account.get()).exists
        assert (await module.get()).exists
        await module.delete()
    finally:
        db.close()
