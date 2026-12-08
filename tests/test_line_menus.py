import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from scripts import rich_menu
from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import decode


async def test_english_library_pagination_and_cache(monkeypatch):
    from src.modules.library import library

    async def run(data):
        messages = await command_handler.process_message(decode(data), None)
        return [m.to_dict() for m in messages]

    monkeypatch.setattr(
        library.nthuapi,
        "get",
        AsyncMock(
            return_value=[
                {
                    "title": f"校方標題 {i}",
                    "pubDate": "2026-12-08",
                    "link": "https://www.lib.nthu.edu.tw/",
                }
                for i in range(11)
            ]
        ),
    )
    en = (await run("v=1&a=library.open&lang=en"))[0]
    zh = (await run("v=1&a=library.open&lang=zh"))[0]
    assert en["altText"] == "Library" and zh["altText"] == "圖書館 模組選單"
    assert "Library spaces" not in str(zh)
    news = en["contents"]["contents"][1]["footer"]["contents"][0]["action"]
    first = await run(news["data"])
    assert "校方標題 9" in str(first)
    next_page = first[-1]["contents"]["footer"]["contents"][0]["action"]
    assert next_page["label"] == "Next page"
    last = await run(next_page["data"])
    assert "校方標題 10" in str(last) and "last page" in str(last)
    back = last[-1]["contents"]["footer"]["contents"][1]["action"]
    assert (await run(back["data"]))[0] == en


def test_all_rich_menu_aliases_and_matching_slots():
    rich_menu.validate()
    menus = {m["richmenu_alias"]: m["richmenu_content"] for m in rich_menu.rich_menu_list}
    for page in ("main", "more"):
        cn, en = (menus[rich_menu.alias(page, lang)] for lang in ("zh", "en"))
        assert cn.chat_bar_text != en.chat_bar_text
        for i, (c, e) in enumerate(zip(cn.areas, en.areas, strict=True)):
            assert c.bounds == e.bounds
            if i < 3:
                for slot, lang, other in ((e, "en", "zh"), (c, "zh", "en")):
                    target = rich_menu.alias(("main", "more", page)[i], other if i == 2 else lang)
                    assert slot.action.rich_menu_alias_id == target
            elif c.action.type == "postback":
                assert decode(c.action.data).replace("lang=zh", "lang=en") == decode(e.action.data)
            else:
                assert e.action.type == c.action.type == "uri"


def test_migration_uploads_before_alias_cutover_and_can_restore(tmp_path, monkeypatch):
    monkeypatch.setattr(rich_menu, "LIFF_ID", "test-liff")
    monkeypatch.setattr(
        rich_menu,
        "rich_menu_list",
        [rich_menu.menu(page, lang) for lang in ("zh", "en") for page in rich_menu.PAGES],
    )
    monkeypatch.setattr(rich_menu.configuration, "access_token", "test")
    api = Mock()
    blob = Mock()
    sequence = Mock()
    sequence.attach_mock(api, "api")
    sequence.attach_mock(blob, "blob")
    aliases = {m["richmenu_alias"]: None for m in rich_menu.rich_menu_list}
    aliases["menu-main"] = "old"
    api.create_rich_menu.side_effect = [SimpleNamespace(rich_menu_id=k + "-id") for k in aliases]
    old = {"aliases": aliases, "default": "old"}
    new = {k: k + "-id" for k in aliases}
    journal = tmp_path / "rollback.json"
    with (
        patch.object(rich_menu, "MessagingApi", return_value=api),
        patch.object(rich_menu, "MessagingApiBlob", return_value=blob),
        patch.object(
            rich_menu, "snapshot", side_effect=[old, {"aliases": new, "default": new["menu-main"]}]
        ),
    ):
        rich_menu.set_rich_menu(journal)
        calls = [c[0] for c in sequence.mock_calls]
        assert max(i for i, c in enumerate(calls) if c == "blob.set_rich_menu_image") < calls.index(
            "api.update_rich_menu_alias"
        )
        assert json.loads(journal.read_text()) == {"before": old, "new": new}
        rich_menu.set_rich_menu(journal, rollback=True)
    api.set_default_rich_menu.assert_called_with("old")
    assert api.delete_rich_menu_alias.call_count == 3
    api.delete_rich_menu.assert_not_called()


async def test_module_errors_and_magic_loop_keep_english(monkeypatch):
    from src.modules.map import nthuapi

    async def run(command):
        return await command_handler.process_message(command, None)

    monkeypatch.setattr(nthuapi, "get", AsyncMock(side_effect=TimeoutError))
    assert await run(decode("v=1&a=map.open&lang=en")) == "Something went wrong. Please try again."
    assert "Unknown command" in await run("@圖書館/不存在 lang=en")
    assert "Unknown module" in await run("@不存在 lang=en")
    story = (await run(decode("v=1&a=magic.story&lang=en")))[0]
    assert all(not "\u4e00" <= ch <= "\u9fff" for ch in story.text)
    again, back = story.quick_reply.items
    assert decode(again.action.data) == "@神奇海螺/笑一下 lang=en"
    assert (await run(decode(back.action.data)))[0].alt_text == "Magic Conch"
