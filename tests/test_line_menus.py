import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from chatbot.app.handlers.command_handler import command_handler
from chatbot.app.handlers.postbacks import DecodedPostback, decode, encode
from scripts import rich_menu


async def test_english_library_pagination_and_cache(monkeypatch):
    from chatbot.modules.library import library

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
    en = (await run("v=1&a=library.open&lang=en"))[-1]
    zh = (await run("v=1&a=library.open&lang=zh"))[-1]
    assert en["altText"] == "Library" and zh["altText"] == "圖書館"
    assert "Library spaces" not in str(zh)
    news = en["contents"]["body"]["contents"][1]["action"]
    assert news["displayText"] == "What’s new at the library?"
    first = await run(news["data"])
    assert "校方標題 9" in str(first)
    next_page = first[-1]["contents"]["footer"]["contents"][0]["action"]
    assert next_page["label"] == "Next page" and "displayText" not in next_page
    last = await run(next_page["data"])
    assert "校方標題 10" in str(last) and "last page" in str(last)
    back = last[-1]["contents"]["footer"]["contents"][1]["action"]
    assert "displayText" not in back
    assert (await run(back["data"]))[-1] == en


@pytest.fixture
def menu_config(monkeypatch, tmp_path):
    monkeypatch.setattr(rich_menu, "JOURNAL_DIRECTORY", tmp_path)
    monkeypatch.setattr(
        rich_menu,
        "rich_menu_list",
        [rich_menu.menu(page, lang) for lang in ("zh", "en") for page in rich_menu.PAGES],
    )
    monkeypatch.setattr(rich_menu.configuration, "access_token", "test")


def test_all_rich_menu_aliases_and_matching_slots(menu_config):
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
            else:
                assert c.action.type == e.action.type == "postback"
                assert c.action.display_text and e.action.display_text
                assert c.action.display_text != e.action.display_text
                assert replace(decode(c.action.data), lang="en") == decode(e.action.data)


@pytest.mark.parametrize("page", ["main", "more"])
@pytest.mark.parametrize("lang", ["zh", "en"])
def test_rich_menu_layout_matches_updated_assets(page, lang, menu_config):
    areas = rich_menu.menu(page, lang)["richmenu_content"].areas
    content_bounds = {
        "main": [
            (0, 200, 800, 800),
            (800, 200, 850, 400),
            (1650, 200, 850, 400),
            (800, 600, 850, 400),
            (1650, 600, 850, 400),
        ],
        "more": [
            (0, 200, 800, 400),
            (800, 200, 800, 400),
            (1600, 200, 900, 400),
            (0, 600, 800, 400),
        ],
    }
    assert [(a.bounds.x, a.bounds.width) for a in areas[:3]] == [
        (0, 1250),
        (1250, 1050),
        (2300, 200),
    ]
    assert all(a.bounds.y == 0 and a.bounds.height == 200 for a in areas[:3])
    assert [
        (a.bounds.x, a.bounds.y, a.bounds.width, a.bounds.height) for a in areas[3:]
    ] == content_bounds[page]
    if page == "more":
        assert len(areas) == 7
        assert [(area.action.label, decode(area.action.data).action) for area in areas[3:]] == [
            ({"zh": "圖書館", "en": "Library"}[lang], "library.open"),
            ({"zh": "學生餐廳", "en": "Dining"}[lang], "dining.open"),
            ({"zh": "體育場館", "en": "Sports Facilities"}[lang], "sports.open"),
            ({"zh": "宿舍洗衣機", "en": "Dorm Laundry"}[lang], "laundry.open"),
        ]
        assert not any(a.bounds.x >= 800 and a.bounds.y >= 600 for a in areas[3:])


def test_migration_uploads_before_alias_cutover_and_can_restore(tmp_path, menu_config):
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
        rich_menu.set_rich_menu(journal.name)
        calls = [c[0] for c in sequence.mock_calls]
        assert max(i for i, c in enumerate(calls) if c == "blob.set_rich_menu_image") < calls.index(
            "api.update_rich_menu_alias"
        )
        record = json.loads(journal.read_text())
        assert record["before"] == old and record["new"] == new
        assert record["uploaded"] == list(aliases)
        assert all(
            call.args[0].name == f"{key}:{record['migration']}"
            for key, call in zip(aliases, api.create_rich_menu.call_args_list, strict=True)
        )
        rich_menu.set_rich_menu(journal.name, rollback=True)
    api.set_default_rich_menu.assert_called_with("old")
    assert api.delete_rich_menu_alias.call_count == 3
    api.delete_rich_menu.assert_not_called()


async def test_module_errors_and_magic_loop_keep_english(monkeypatch):
    from chatbot.modules.map import nthuapi

    async def run(command):
        return await command_handler.process_message(command, None)

    monkeypatch.setattr(nthuapi, "get", AsyncMock(side_effect=TimeoutError))
    assert await run(decode("v=1&a=map.open&lang=en")) == "Something went wrong. Please try again."
    assert "Unknown command" in await run("@圖書館/不存在 lang=en")
    assert "Unknown module" in await run("@不存在 lang=en")
    story = (await run(decode("v=1&a=magic.story&lang=en")))[0]
    assert all(not "\u4e00" <= ch <= "\u9fff" for ch in story.text)
    again, back = story.quick_reply.items
    assert decode(again.action.data) == DecodedPostback("magic.story", "en", {})
    assert (await run(decode(back.action.data)))[-1].alt_text == "Magic Conch"


@pytest.mark.parametrize("fail_at", ["create", "upload", "switch"])
def test_partial_migration_journal_rolls_back_and_allows_new_attempt(
    tmp_path, menu_config, fail_at
):
    api, blob = Mock(), Mock()
    journal = tmp_path / "interrupted.json"
    aliases = {
        item["richmenu_alias"]: f"old-{index}"
        for index, item in enumerate(rich_menu.rich_menu_list)
    }
    before = {"aliases": aliases.copy(), "default": "old-default"}
    created = []

    def create(request):
        menu = SimpleNamespace(name=request.name, rich_menu_id=f"new-{len(created)}")
        created.append(menu)
        if fail_at == "create" and len(created) == 2:
            raise TimeoutError
        return menu

    def upload(*_args, **_kwargs):
        if fail_at == "upload" and len(created) == 2:
            raise TimeoutError

    def point(_api, key, previous, target):
        assert aliases[key] == previous
        aliases[key] = target
        # LINE applied the change, but the updater never got the response.
        if fail_at == "switch" and key == "menu-more" and target.startswith("new-"):
            raise TimeoutError

    api.create_rich_menu.side_effect = create
    api.get_rich_menu_list.side_effect = lambda: SimpleNamespace(
        richmenus=[*created, SimpleNamespace(name="menu-main", rich_menu_id="existing")]
    )
    blob.set_rich_menu_image.side_effect = upload
    with (
        patch.object(rich_menu, "MessagingApi", return_value=api),
        patch.object(rich_menu, "MessagingApiBlob", return_value=blob),
        patch.object(
            rich_menu,
            "snapshot",
            side_effect=lambda _: {"aliases": aliases.copy(), "default": "old-default"},
        ),
        patch.object(rich_menu, "point", side_effect=point),
    ):
        with pytest.raises(TimeoutError):
            rich_menu.set_rich_menu(journal.name)
        partial = json.loads(journal.read_text())
        assert partial["before"] == before
        if fail_at == "upload":
            assert partial["new"]["menu-more"] == "new-1"
            assert partial["uploaded"] == ["menu-main"]
        with pytest.raises(FileExistsError):
            rich_menu.set_rich_menu(journal.name)
        rich_menu.set_rich_menu(journal.name, rollback=True)
        rich_menu.set_rich_menu(journal.name, rollback=True)
        assert aliases == before["aliases"]
        ids = json.loads(journal.read_text())["new"]
        assert ids["menu-more"] == "new-1" and "existing" not in ids.values()
        api.delete_rich_menu.assert_not_called()


@pytest.mark.parametrize(
    "journal",
    ["../rollback.json", "nested/rollback.json", "/tmp/rollback.json", "rollback.txt", "."],
)
def test_journal_path_rejects_paths_outside_journal_directory(menu_config, journal):
    with pytest.raises(ValueError, match=r"Journal must be a \.json filename"):
        rich_menu.journal_path(journal)


def test_rich_menu_dry_run_does_not_require_liff_id(menu_config):
    rich_menu.validate()


@pytest.mark.parametrize(
    "payload",
    [
        "v=1&a=magic.open&lang=en&lang=zh",
        "v=1&a=transport.coach&lang=en&stop=mackay",
        "v=1&a=transport.coach&lang=en&direction=taipei",
        "v=1&a=transport.bike&lang=zh&stop=nanda",
        "v=1&a=shuttle.timetable&lang=zh&direction=up",
        "v=1&a=shuttle.arrivals&lang=en&direction=up&stop=north&limits=3",
        "v=1&a=shuttle.arrivals&lang=en&direction=up&stop=north&bus_type=main",
        "v=1&a=onboarding.task&lang=en&n=other",
        "v=1&a=map.location&lang=en&query=%FF",
        "v=1&a=map.location&lang=en&query=%xy",
        "v=1&a=map.location&lang=en&query=" + "x" * 300,
        "v=1&a=shuttle.arrivals&lang=en&direction=up&stop=north&stop_name=NTHU",
    ],
)
def test_invalid_or_overlength_postbacks(payload):
    with pytest.raises(ValueError):
        decode(payload)


def test_percent_encoding_round_trips_unicode_even_with_long_labels():
    name = "實驗室🧪 & 組別=3+4 " * 5
    assert decode(encode("map.location", "en", query=name)).params == {"query": name}
