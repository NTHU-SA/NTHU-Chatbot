import copy
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import decode
from src.core.locale import current_locale
from src.modules import dining, laundry
from src.modules import map as campus_map
from src.modules import sports
from src.modules.bus import bus
from src.modules.library import library
from src.utils import announcecrawler


def command(**params):
    return SimpleNamespace(params=params)


class _FixedNoon(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 11, 4, 12, 0, tzinfo=tz)


def fake_api(module, return_value=None):
    return patch.object(module.nthuapi, "get", new=AsyncMock(return_value=return_value))


# -- NTHU Mods deep links --
def _deep_link_actions(messages):
    contents = messages[1].contents
    cards = contents.contents if contents.type == "carousel" else [contents]
    return [action for card in cards for action in [item.action for item in card.body.contents]]


def test_laundry_menu_links_every_dorm_to_nthumods():
    messages = laundry.laundry_menu(command())
    actions = _deep_link_actions(messages)
    urls = [action.uri for action in actions]

    assert messages[0].text == "選擇宿舍，查看洗衣機與烘衣機的即時狀態。"
    assert urls[0] == "https://nthumods.com/zh/laundry"
    assert [url.removeprefix("https://nthumods.com/zh/laundry?dorm=") for url in urls[1:]] == [
        dorm for _, _, dorm in laundry.DORMS
    ]
    assert all(action.uri.startswith("https://nthumods.com/zh/") for action in actions)


def test_sports_menu_links_facilities_and_keeps_weight_room_name():
    messages = sports.sports_menu(command())
    actions = _deep_link_actions(messages)
    urls = [action.uri for action in actions]

    assert len(messages[1].contents.contents) == 3
    assert urls[0] == "https://nthumods.com/zh/sports-venues"
    facilities = [action.uri.partition("facility=")[2] for action in actions[1:]]
    assert len(facilities) == 18
    assert (
        "%E9%AB%94%E8%83%BD%E8%A8%93%E7%B7%B4%E5%AE%A4%28%E9%87%8D%E8%A8%93%E5%AE%A4%29"
        in facilities
    )


def test_nthumods_deeplinks_follow_the_current_locale():
    token = current_locale.set("en")
    try:
        laundry_actions = _deep_link_actions(laundry.laundry_menu(command()))
        sports_actions = _deep_link_actions(sports.sports_menu(command()))
    finally:
        current_locale.reset(token)

    assert laundry_actions[0].label == "All dorms"
    assert all(len(action.label) <= 20 for action in laundry_actions + sports_actions)
    assert all(
        action.uri.startswith("https://nthumods.com/en/")
        for action in laundry_actions + sports_actions
    )


async def test_nthumods_commands_are_independent_registered_entries():
    for data, module, label in (
        ("@洗衣機", "laundry", "洗衣機即時狀態"),
        ("@laundry", "laundry", "Laundry availability"),
        ("v=1&a=sports.open&lang=en", "sports", "Sports venue information"),
    ):
        command = decode(data) if data.startswith("v=") else data
        assert command_handler.parse_command(command)[0] == module
        messages = await command_handler.process_message(command, None)
        assert messages[1].alt_text == label
        assert messages[1].contents.type == "carousel"


async def test_campus_menus_link_to_localized_external_services():
    for lang, directory_url in (
        ("zh", "https://nthumods.com/zh/directory"),
        ("en", "https://nthumods.com/en/directory"),
    ):
        token = current_locale.set(lang)
        try:
            info = await command_handler.auto_generate_default_menu("info")
            affair = await command_handler.auto_generate_default_menu("affair")
        finally:
            current_locale.reset(token)

        info_actions = [item.action for item in info[0].contents.body.contents]
        affair_actions = [item.action for item in affair[0].contents.body.contents]
        assert any(
            getattr(action, "uri", None) == "https://chumei.observe.tw/" for action in info_actions
        )
        assert any(getattr(action, "uri", None) == directory_url for action in affair_actions)
        if lang == "zh":
            event_action = next(
                action
                for action in info_actions
                if getattr(action, "uri", None) == "https://chumei.observe.tw/"
            )
            directory_action = next(
                action for action in affair_actions if getattr(action, "uri", None) == directory_url
            )
            assert event_action.label == "竹梅活動觀測站"
            assert directory_action.label == "校園通訊錄"


# -- bus --
async def test_bus_stop_picker_uses_canonical_endpoint_without_mutating_cached_data():
    stops = [
        {"name": "North Gate", "name_en": "North Gate", "latitude": "24.79", "longitude": "120.99"}
    ]
    original = copy.deepcopy(stops)
    with fake_api(bus, stops) as get:
        messages = await bus.select_stops(command(direction="down"))

    get.assert_awaited_once_with("/buses/stops")
    action = messages[0].quick_reply.items[0].action
    assert action.label == "North Gate"
    assert decode(action.data).params == {"stop_name": "North Gate", "direction": "down"}
    assert stops == original


async def test_bus_arrivals_use_detailed_schedules_and_escape_json():
    schedules = [
        {
            "arrive_time": "12:05",
            "dep_info": {
                "time": "12:00",
                "dep_stop": 'North "Gate"',
                "description": "First line\nSecond line",
                "bus_type": "large-sized_bus",
                "line": "main_red",
            },
            "stops_time": [
                {"stop": "Other Stop", "arrive_time": "12:01"},
                {"stop": "North Gate", "arrive_time": "12:05"},
            ],
        },
    ]
    original = copy.deepcopy(schedules)
    # 首末班要固定住：用合成班表推出來的話，結果會隨實際時鐘在
    # 「尚未發車」與到站卡之間跳動。現在時間也固定在平日中午，否則在
    # 首班車之前（例如台北凌晨）跑測試只會拿到「尚未發車」。
    with (
        fake_api(bus, schedules) as get,
        patch.object(bus, "_day_bounds", new=AsyncMock(return_value=("07:00", "22:00"))),
        patch.object(bus, "datetime", _FixedNoon),
    ):
        messages = await bus.query_stop_bus(command(stop_name="North Gate"))

    schedule_call = get.await_args_list[0]
    assert schedule_call.kwargs["cache"] is False
    assert schedule_call.kwargs["params"] == {
        "day": "current",
        "limit": bus.API_FETCH_LIMIT,
        "route": "all",
        "direction": "up",
        "stop": "North Gate",
        "details": True,
    }
    assert schedules == original
    assert len(messages) == 2
    bubbles = messages[1].contents.contents
    assert len(bubbles) == 1
    rows = [item.text for item in bubbles[0].body.contents if item.type == "text"]
    assert rows[0] == "預計 12:05 到站"
    table = next(item for item in bubbles[0].body.contents if item.type == "box")
    assert [cell.text for cell in table.contents[1].contents] == ['North "Gate"發車', "12:00"]
    assert "First line\nSecond line" in rows


async def test_bus_empty_schedules_explain_why_there_is_nothing_to_show(monkeypatch):
    monkeypatch.setenv("TRANSPORT_ENABLED", "false")
    """空班表不再只回一句抱歉，而是說明是尚未發車還是末班已過。"""
    with fake_api(bus, []):
        messages = await bus.query_stop_bus(command(stop_name="North Gate"))
    assert len(messages) == 2
    assert messages[0].type == "text"
    actions = [decode(item.action.data).action for item in messages[1].quick_reply.items]
    assert "shuttle.timetable" not in actions and "shuttle.arrivals" in actions
    bubble = messages[1].contents
    assert bubble.type == "bubble"
    # 班表整個拿不到時首末班為 None，必定是「今日無班次」，與時鐘無關
    assert bubble.body.contents[0].text == "今日無班次"


# -- library --
async def test_library_space_preserves_zero_and_escapes_zone_names():
    spaces = [
        {"spacetype": 1, "spacetypename": "Room", "zoneid": "1", "zonename": 'Room "A"', "count": 0}
    ]
    with fake_api(library, spaces) as get:
        messages = await library.lib_space_flex_message(command())
    get.assert_awaited_once_with("/libraries/spaces", cache=False)
    assert "查詢時間：" in messages[0].text
    assert [decode(item.action.data).action for item in messages[1].quick_reply.items] == [
        "library.spaces",
        "library.open",
    ]
    row = messages[1].contents.body.contents[2]
    assert row.contents[0].text == 'Room "A"'
    assert row.contents[1].text == "0"
    assert [button.action.uri for button in messages[1].contents.footer.contents] == [
        "https://libsms.lib.nthu.edu.tw/build/",
        "https://nthumods.com/zh/library",
    ]


async def test_library_menu_links_to_external_library_services():
    for lang, nthumods_url in (
        ("zh", "https://nthumods.com/zh/library"),
        ("en", "https://nthumods.com/en/library"),
    ):
        token = current_locale.set(lang)
        try:
            menu = await command_handler.process_message(
                decode(f"v=1&a=library.open&lang={lang}"), None
            )
            with fake_api(library, [{"zonename": "總館", "count": 1}]):
                spaces = await library.lib_space_flex_message(command())
        finally:
            current_locale.reset(token)

        actions = {item.action.label: item.action for item in menu[-1].contents.body.contents}
        assert actions["圖書館官網" if lang == "zh" else "Library website"].uri == (
            "https://www.lib.nthu.edu.tw/"
        )
        assert actions["數位圖書館" if lang == "zh" else "Digital library"].uri == (
            "https://elib.lib.nthu.edu.tw/"
        )
        assert spaces[1].contents.footer.contents[1].action.uri == nthumods_url


async def test_library_rss_accepts_command_event_and_does_not_mutate_cache():
    entries = [
        {
            "title": "News" * 20,
            "pubDate": "Tue, 15 Sep 2026 11:20:55 +0800",
            "link": None,
            "image": {"url": "https://www.lib.nthu.edu.tw/image.jpg"},
        }
    ]
    original = copy.deepcopy(entries)
    with fake_api(library, entries) as get:
        first = await library.rss(command(type="branches", page="1"))
        second = await library.rss(command(type="branches", page="1"))
    assert get.await_count == 2
    get.assert_awaited_with("/libraries/rss/branches")
    assert entries == original
    assert [m.to_dict() for m in first] == [m.to_dict() for m in second]
    assert [m.type for m in first] == ["text", "flex", "flex"]
    assert first[1].contents.contents[0].header.contents[0].text == "News" * 20
    assert "type=branches" in first[2].contents.footer.contents[0].action.data
    assert (
        first[1].contents.contents[0].footer.contents[0].action.uri
        == "https://www.lib.nthu.edu.tw/"
    )


async def test_library_empty_rss_page_returns_text():
    with fake_api(library, []):
        messages = await library.rss(command())
    assert messages[0].type == "text"


async def test_library_empty_space_returns_text():
    with fake_api(library, []):
        messages = await library.lib_space_flex_message(command())
    assert messages[0].type == "text"


# -- dining --
async def test_dining_weekend_filters_by_schedule_and_flattens_buildings():
    restaurants = [
        {
            "area": "Food Court",
            "name": "Cafe",
            "phone": "",
            "note": "",
            "image": None,
            "schedule": {"weekday": "09:00-17:00", "saturday": "10:00-14:00"},
        }
    ]
    buildings = [{"building": "Food Court", "restaurants": restaurants}, {"building": "Empty"}]
    with fake_api(dining, buildings) as get:
        messages = await dining.weekend_restaurants_command(command(schedule="saturday"))
    get.assert_awaited_once_with("/dining", params={"schedule": "saturday"}, cache=True)
    assert "週六" in messages[0].text
    card = messages[1].contents.contents[0]
    assert "10:00-14:00" in card.body.contents[0].text
    assert "09:00-17:00" not in card.body.contents[0].text
    assert len(card.footer.contents) == 2
    assert "Food%20Court" in card.footer.contents[1].action.uri


async def test_dining_random_restaurant_handles_empty_buildings():
    with fake_api(dining, [{"building": "Empty", "restaurants": []}]) as get:
        messages = await dining.handle_random_restaurant(command())
    get.assert_awaited_once_with("/dining")
    assert messages[0].type == "text"


async def test_dining_directory_and_building_lookup_use_canonical_endpoint():
    buildings = [
        {
            "building": "Food Court",
            "restaurants": [
                {
                    "area": "Food Court",
                    "name": "Cafe",
                    "phone": "",
                    "note": "",
                    "image": None,
                    "schedule": {"weekday": "09:00-17:00"},
                }
            ],
        }
    ]
    original = copy.deepcopy(buildings)
    with fake_api(dining, buildings) as get:
        directory = await dining.handle_building_directory(command())
        restaurants = await dining.building_restaurant_command(command(building_name="Food Court"))
    assert get.await_args_list[0].args == ("/dining",)
    get.assert_awaited_with("/dining", params={"building_name": "Food Court"})
    assert decode(directory[0].quick_reply.items[0].action.data).params == {
        "building_name": "Food Court"
    }
    assert "Food Court" in restaurants[0].text
    assert restaurants[1].type == "flex"
    assert buildings == original


async def test_dining_today_is_not_cached():
    with fake_api(dining, []) as get:
        await dining.weekend_restaurants_command(command(schedule="today"))
    get.assert_awaited_once_with("/dining", params={"schedule": "today"}, cache=False)


# -- announcements --
ANNOUNCEMENT_PARAMS = {"department": "Office", "language": "zh-tw"}


async def test_announcement_board_title_matching_ignores_extra_whitespace():
    boards = [
        {
            "title": "最新公告  - 清華書院",
            "language": "zh-tw",
            "link": "https://example.test/board",
            "articles": [
                {"title": "公告一", "date": "2026-09-18", "link": "https://example.test/1"}
            ],
        }
    ]
    with fake_api(announcecrawler, boards):
        intro, message = await announcecrawler.get(
            "清華學院住宿書院", "最新公告 - 清華書院", intro="公告"
        )
    assert intro.text == "公告\n最新公告日期：2026-09-18"
    assert message.contents.contents[0].header.contents[0].text == "公告一"


async def test_announcement_repeated_calls_handle_nullable_articles_without_mutation():
    boards = [
        {
            "title": "News",
            "language": "zh-tw",
            "link": "https://nthu.edu.tw/",
            "articles": [{"title": None, "link": None, "date": None}],
        }
    ]
    original = copy.deepcopy(boards)
    with fake_api(announcecrawler, boards) as get:
        first = await announcecrawler.get("Office", "News", intro="News")
        second = await announcecrawler.get("Office", "News", intro="News")
    assert get.await_count == 2
    get.assert_awaited_with("/announcements", params=ANNOUNCEMENT_PARAMS)
    assert [m.to_dict() for m in first] == [m.to_dict() for m in second]
    assert first[0].text == "News"
    assert boards == original


async def test_announcement_empty_returns_text():
    with fake_api(announcecrawler, []):
        (message,) = await announcecrawler.get("Office", "News", intro="News")
    assert message.type == "text"


async def test_announcement_board_name_is_filtered_locally_not_as_article_title():
    boards = [
        {
            "title": "Other",
            "language": "zh-tw",
            "articles": [{"title": "Unrelated", "link": "https://nthu.edu.tw/other", "date": None}],
        },
        {
            "title": "News",
            "language": "zh-tw",
            "articles": [
                {"title": "Bus schedule", "link": "https://nthu.edu.tw/bus", "date": None}
            ],
        },
    ]
    with fake_api(announcecrawler, boards) as get:
        _, message = await announcecrawler.get("Office", "News", intro="News")
    get.assert_awaited_once_with("/announcements", params=ANNOUNCEMENT_PARAMS)
    assert len(message.contents.contents) == 1
    assert message.contents.contents[0].header.contents[0].text == "Bus schedule"


# -- map --
async def test_map_fuzzy_locations_are_returned():
    locations = [{"name": "Main Library", "latitude": "24.79", "longitude": "120.99"}]
    with fake_api(campus_map, locations) as get:
        messages = await campus_map.handle_location_command(command(query="Library"))
    get.assert_awaited_once_with("/locations", params={"name": "Library", "fuzzy": True})
    assert messages[0].title == "Main Library"
    assert messages[0].latitude == 24.79


async def test_map_missing_location_query_does_not_call_api():
    with fake_api(campus_map) as get:
        messages = await campus_map.handle_location_command(command())
    get.assert_not_awaited()
    assert messages[0].type == "text"


async def test_map_picker_uses_canonical_locations_endpoint(monkeypatch):
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS", raising=False)
    locations = [
        {
            "name": "總圖書館",
            "name_en": "Main Library",
            "latitude": "24.79",
            "longitude": "120.99",
        },
        {"name": "沒有英文名稱", "latitude": "24.78", "longitude": "120.98"},
    ]
    token = current_locale.set("en")
    try:
        with fake_api(campus_map, locations) as get:
            messages = await campus_map.list_quick_reply(command())
    finally:
        current_locale.reset(token)
    get.assert_awaited_once_with("/locations")
    assert [message.type for message in messages] == ["image", "image", "text"]
    assert [message.original_content_url for message in messages[:2]] == list(
        campus_map.CAMPUS_MAP_IMAGE_URLS
    )
    assert [message.preview_image_url for message in messages[:2]] == [
        f"{campus_map.DEFAULT_CAMPUS_MAP_PREVIEW_ORIGIN}/{path}"
        for path in campus_map.CAMPUS_MAP_PREVIEW_PATHS
    ]
    assert "3D campus guide" in messages[2].text
    assert campus_map.CAMPUS_3D_MAP_URL in messages[2].text
    assert "You can also enter where you want to go" in messages[2].text
    quick_reply_items = messages[2].quick_reply.items
    assert [item.action.label for item in quick_reply_items] == ["Main Library"]
    assert decode(quick_reply_items[0].action.data).params == {"query": "Main Library"}


async def test_map_picker_keeps_images_when_locations_are_unavailable():
    with fake_api(campus_map, []):
        messages = await campus_map.list_quick_reply(command())
    assert [message.type for message in messages] == ["image", "image", "text"]
    assert "目前沒有地點資料" in messages[2].text
    assert campus_map.CAMPUS_3D_MAP_URL in messages[2].text


def test_map_picker_previews_are_small_and_follow_the_deployment_origin(monkeypatch):
    frontend = Path(__file__).resolve().parents[1] / "frontend"
    for path in campus_map.CAMPUS_MAP_PREVIEW_PATHS:
        assert (frontend / path).stat().st_size <= 1_000_000

    monkeypatch.setenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5500, https://nthusa-chatbot-staging.web.app",
    )
    messages = campus_map.campus_map_messages()
    assert all(
        message.preview_image_url.startswith("https://nthusa-chatbot-staging.web.app/")
        for message in messages
    )


async def test_map_exact_matches_still_take_priority_over_fuzzy_results():
    locations = [
        {"name": "Main Library Annex", "latitude": "24.80", "longitude": "121.00"},
        {"name": "Main Library", "latitude": "24.79", "longitude": "120.99"},
    ]
    with fake_api(campus_map, locations):
        messages = await campus_map.handle_location_command(command(query="Main Library"))
    assert len(messages) == 1
    assert messages[0].title == "Main Library"


async def test_map_english_name_matches_exactly_and_localizes_location_card():
    locations = [
        {
            "name": "社團空間分館",
            "name_en": "Student Club Room",
            "latitude": "24.80",
            "longitude": "121.00",
        },
        {
            "name": "社團空間",
            "name_en": "Student Club Room Annex",
            "latitude": "24.79",
            "longitude": "120.99",
        },
    ]
    token = current_locale.set("en")
    try:
        with fake_api(campus_map, locations) as get:
            messages = await campus_map.handle_location_command(command(query="Student Club Room"))
    finally:
        current_locale.reset(token)

    get.assert_awaited_once_with("/locations", params={"name": "Student Club Room", "fuzzy": True})
    assert len(messages) == 1
    assert messages[0].title == "Student Club Room"
    assert messages[0].address == "Student Club Room"


async def test_department_directory_fetches_canonical_directory():
    from src.app import _fetch_departments
    from src.utils import nthuapi

    units = [{"name": "資訊工程學系", "index": "CS"}]
    with patch.object(nthuapi, "get", new=AsyncMock(return_value=units)) as get:
        assert await _fetch_departments() == units
    get.assert_awaited_once_with("/directory")


# -- registration --
async def test_magic_share_command_uses_current_branding_without_duplicate_menu_entry():
    from src.app.handlers.command_handler import command_handler

    messages = await command_handler.process_message("@神奇海螺/分享清華校園情報員", "user")
    assert messages[0].text == "汪！歡迎分享給更多朋友認識我！"

    menu = await command_handler.process_message("@神奇海螺", "user")
    titles = [row.action.label for row in menu[-1].contents.body.contents]
    assert titles.count("分享清華校園情報員") == 1
    assert "分享狗狗情報員" not in titles


def test_tzaiwu_module_is_removed():
    """載物書院功能已停用：指令前綴與模組都不能再被註冊。"""
    from src.app.handlers.command_handler import command_handler

    assert "tzaiwu" not in command_handler.modules
    assert "載物書院" not in command_handler.prefix_to_module_name


def test_menu_module_points_at_real_modules():
    from src.app.handlers.command_handler import command_handler
    from src.modules import menu  # noqa: F401 - registers commands

    for registered in command_handler.modules["menu"].commands.values():
        data = registered.menu_info.actions[0].data
        prefix = decode(data).command[1:].split("/")[0]
        assert prefix in command_handler.prefix_to_module_name, data


def test_developer_test_module_is_not_exposed():
    """開發測試用的指令（會 sleep 佔住 worker）不能在正式環境被任何人觸發。"""
    from src.app.handlers.command_handler import command_handler

    assert "dev" not in command_handler.modules
    assert "開發者" not in command_handler.prefix_to_module_name


async def test_commands_are_logged_without_user_text():
    """隱私權政策承諾 @ 指令只記錄使用的功能：指令文字、參數與錯誤細節都不能進 log。"""
    from loguru import logger

    from src.app.handlers.command_handler import command_handler

    lines: list[str] = []
    sink = logger.add(lines.append, level="DEBUG", format="{message}")
    try:
        await command_handler.process_message("@公車 我的秘密行程 地點=宿舍 孤兒參數", "usr_x")
        await command_handler.process_message("@不存在的秘密模組 查詢", "usr_x")
    finally:
        logger.remove(sink)
    logged = "".join(lines)
    for secret in ("秘密", "宿舍", "孤兒參數"):
        assert secret not in logged


async def test_job_intro_uses_only_dates_visible_in_the_carousel():
    from src.app.handlers.command_handler import command_handler

    articles = [
        {"title": str(index), "date": stamp, "link": "https://www.nthu.edu.tw/"}
        for index, stamp in enumerate(
            [None, "bad date", "2026-10-05", "2026-10-06", *["2026-10-04"] * 6, "2026-11-01"]
        )
    ]
    boards = [{"title": "校內徵才", "language": "zh-tw", "articles": articles}]
    with fake_api(announcecrawler, boards):
        intro, card = await command_handler.process_message("@公佈欄/清華校內工讀", None)
    assert intro.text == "本汪把校內徵才公告叼回來了 🐾\n最新公告日期：2026-10-06"
    assert len(card.contents.contents) == 10
    assert intro.quick_reply is None
    assert decode(card.quick_reply.items[0].action.data).action == "info.open"


async def test_full_restaurant_reply_keeps_every_carousel_and_navigation():
    restaurant = {
        "area": "A",
        "name": "Cafe",
        "image": None,
        "note": "",
        "schedule": {"sunday": "11:00"},
    }
    with fake_api(dining, [{"restaurants": [restaurant] * 50}]):
        messages = await dining.weekend_restaurants_command(command(schedule="sunday"))
    assert [len(m.contents.contents) for m in messages] == [10] * 5
    assert messages[-1].quick_reply
    assert all(m.quick_reply is None for m in messages[:-1])
