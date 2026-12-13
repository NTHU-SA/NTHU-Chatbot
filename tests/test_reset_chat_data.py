import pytest
from google.cloud import firestore

from scripts.reset_chat_data import COLLECTIONS, inventory, run


class FakeQuery:
    def __init__(self, documents):
        self.documents = documents

    async def stream(self):
        for document in self.documents:
            yield document


class FakeCollection:
    def __init__(self, documents=()):
        self.documents = list(documents)

    def select(self, _field_paths):
        return FakeQuery(document for document in self.documents if document.exists)

    async def list_documents(self):
        for document in self.documents:
            yield document


class FakeDocument:
    def __init__(self, *, exists=True, subcollections=()):
        self.exists = exists
        self.subcollections = subcollections

    async def collections(self):
        for collection in self.subcollections:
            yield collection


class FakeDatabase:
    def __init__(self, collections):
        self.collections = collections

    def collection(self, name):
        return self.collections.get(name, FakeCollection())


async def test_inventory_recurses_through_missing_parents_and_nested_subcollections():
    leaf = FakeDocument()
    nested = FakeDocument(subcollections=(FakeCollection((leaf,)),))
    missing_parent = FakeDocument(exists=False, subcollections=(FakeCollection((nested,)),))
    direct = FakeDocument()
    db = FakeDatabase({"conversations": FakeCollection((direct, missing_parent))})

    counts = await inventory(db)

    assert counts == {
        **dict.fromkeys(COLLECTIONS, 0),
        "conversations": 3,
    }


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
