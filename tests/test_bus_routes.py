import copy
import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from linebot.v3.messaging import FlexContainer

from src.app.handlers.postbacks import encode
from src.modules.bus import bus
from templates.messages.bus_message import (
    BUS_TYPE_NAMES,
    CARD_ROUTE_LABEL,
    UNKNOWN_LABEL,
    bus_arrival_carousel,
    bus_menu_bubble,
    bus_reply,
    countdown_text,
    direction_bubble,
    direction_title,
    no_bus_bubble,
    runs_today,
    service_state,
    split_note,
)
from templates.messages.flex_theme import FLEX_THEME

NOON = datetime(2026, 10, 23, 12, 0)  # 星期五
FRIDAY = NOON
MONDAY = datetime(2026, 10, 26, 12, 0)
BOUNDS = {"first_time": "07:31", "last_time": "23:29", "tomorrow_first": "08:49"}


def arrival(**changes):
    return {
        "arrive_time": "12:10",
        "dep_time": "12:05",
        "dep_stop": "校門",
        "description": "",
        "bus_type": "middle-sized_bus",
        "line": "main_red",
        "stops": ["北校門口", "綜二館", "台積館"],
        **changes,
    }


def cards(arrivals, stop="綜二館", direction="上山", now=NOON):
    return bus_arrival_carousel(arrivals, stop, direction, now)["contents"]


def timetable_rows(card):
    return [
        [cell["text"] for cell in row["contents"]]
        for group in card["body"]["contents"]
        for row in group.get("contents", [])
        if row.get("layout") == "horizontal"
    ]


def body_text(card):
    return [item.get("text", "") for item in card["body"]["contents"] if item["type"] == "text"]


# ─────────────────────── 一條線一張卡 ───────────────────────


def test_each_route_becomes_one_card_in_fixed_colour_order():
    result = cards(
        [
            arrival(line="nanda_route_1", arrive_time="12:30"),
            arrival(line="main_green", arrive_time="12:20"),
            arrival(line="main_red", arrive_time="12:10"),
        ]
    )
    assert [card["header"]["contents"][0]["text"] for card in result] == [
        CARD_ROUTE_LABEL["red"],
        CARD_ROUTE_LABEL["green"],
        CARD_ROUTE_LABEL["blue"],
    ]
    for card, family in zip(result, ("red", "green", "blue"), strict=True):
        assert card["header"]["backgroundColor"] == FLEX_THEME["colors"]["tint"]
        assert card["header"]["contents"][0]["color"] == FLEX_THEME["routes"][family]["ink"]
        assert card["body"]["contents"][0]["color"] == FLEX_THEME["routes"][family]["ink"]


def test_card_count_follows_the_lines_that_actually_serve_the_stop():
    """下山紅線不經過人社院，所以張數必須能是 1~3，不能寫死成 3。"""
    assert len(cards([arrival(line="main_green")])) == 1
    assert len(cards([arrival(line="main_green"), arrival(line="nanda_route_2")])) == 2
    assert (
        len(
            cards(
                [
                    arrival(line="main_red"),
                    arrival(line="main_green"),
                    arrival(line="nanda_route_2"),
                ]
            )
        )
        == 3
    )


def test_same_line_collapses_into_one_card_with_later_arrivals_listed():
    result = cards(
        [
            arrival(line="main_red", arrive_time="12:40"),
            arrival(line="main_red", arrive_time="12:10"),
            arrival(line="main_red", arrive_time="12:25"),
        ]
    )
    assert len(result) == 1
    rows = body_text(result[0])
    assert rows[0] == "預計 12:10 到站"
    assert timetable_rows(result[0]) == [
        ["校門發車", "12:05"],
        ["本站後續到站", "12:25\u200212:40"],
    ]
    assert "依班表推估" in result[0]["header"]["contents"][1]["text"]


def test_unknown_route_keeps_the_departure_on_a_neutral_card():
    """沒有 line 時不依車種猜測，但也不能讓班次憑空消失。"""
    result = cards([arrival(line="")])
    assert result[0]["header"]["contents"][0]["text"] == UNKNOWN_LABEL
    assert result[0]["header"]["contents"][0]["color"] == FLEX_THEME["colors"]["muted"]


def test_unknown_route_card_sorts_after_the_known_lines():
    result = cards([arrival(line=""), arrival(line="main_red")])
    assert [card["header"]["contents"][0]["text"] for card in result] == [
        CARD_ROUTE_LABEL["red"],
        UNKNOWN_LABEL,
    ]


# ─────────────────────── 卡片內容 ───────────────────────


@pytest.mark.parametrize(
    "arrive_time, expected",
    [("12:10", "還有 10 分鐘"), ("12:00", "即將進站"), ("11:59", "即將進站"), (None, "時間未知")],
)
def test_countdown_reads_as_waiting_time_not_a_raw_difference(arrive_time, expected):
    rows = body_text(cards([arrival(arrive_time=arrive_time)])[0])
    assert any(row.startswith(expected) for row in rows)


def test_vehicle_names_are_short_enough_for_a_narrow_card():
    assert BUS_TYPE_NAMES["large-sized_bus"] == "大型車"
    assert BUS_TYPE_NAMES["middle-sized_bus"] == "中型車"
    rows = body_text(cards([arrival(bus_type="large-sized_bus")])[0])
    assert "大型車" in rows[1]


def test_stops_line_marks_the_user_stop_and_keeps_the_prefix():
    card = cards([arrival(stops=["北校門口", "綜二館", "台積館"])], stop="綜二館")[0]
    line = card["body"]["contents"][-1]
    assert line["text"].startswith("經過 ")
    here = [span for span in line["contents"] if span.get("weight") == "bold"]
    assert [span["text"] for span in here] == ["綜二館"]
    assert "台積" in line["text"] and "台積館" not in line["text"]


def test_departure_stop_and_time_survive_the_redesign():
    """發車站點與時間是部長指名要留的欄位。"""
    card = cards([arrival(dep_stop="台積館", dep_time="12:05")])[0]
    assert timetable_rows(card) == [["台積發車", "12:05"]]


# ─────────────────────── 備註分流 ───────────────────────


@pytest.mark.parametrize(
    "description, fare, other",
    [
        ("大型巴士", None, None),
        ("大型巴士,週六有行駛", None, "週六有行駛"),
        ("此為付費市區公車(83號公車直達兩校區)", "此為付費市區公車(83號公車直達兩校區)", None),
        ("週六有行駛", None, "週六有行駛"),
        ("   ", None, None),
        (None, None, None),
    ],
)
def test_vehicle_wording_is_dropped_and_fares_are_separated(description, fare, other):
    assert split_note(description) == (fare, other)


def test_duplicate_vehicle_note_does_not_appear_next_to_the_vehicle_name():
    rows = body_text(cards([arrival(bus_type="large-sized_bus", description="大型巴士")])[0])
    assert "大型車" in rows[1]
    assert "大型巴士" not in "".join(rows)


def test_paid_routes_get_their_own_warning_badge_not_grey_small_print():
    card = cards([arrival(description="此為付費市區公車(83號公車直達兩校區)")])[0]
    badge = next(item for item in card["body"]["contents"] if item["type"] == "box")
    assert badge["backgroundColor"] == FLEX_THEME["colors"]["warning_tint"]
    assert badge["contents"][0]["color"] == FLEX_THEME["colors"]["warning"]
    assert badge["contents"][0]["weight"] == "bold"
    assert badge["contents"][0]["text"].startswith("💰")
    # 標籤緊跟在倒數後面，不是滑到最底才看到
    assert card["body"]["contents"].index(badge) == 2


@pytest.mark.parametrize(
    "description, weekday, runs",
    [
        ("週五停駛", 4, False),  # 星期五
        ("週五停駛", 1, True),  # 星期二照常
        ("停駛", 4, False),  # 沒指定星期就保守當作不開
        ("週六有行駛", 5, True),
        ("大型巴士,週六有行駛", 4, True),
        ("此為付費市區公車", 4, True),
        ("", 4, True),
        (None, 4, True),
    ],
)
def test_suspension_is_matched_against_today_not_any_weekday(description, weekday, runs):
    assert runs_today(description, weekday) is runs


def test_suspended_departures_never_reach_a_card():
    """API 在星期五照樣回傳標註週五停駛的班次，過濾是我們的責任。"""
    container = bus_reply(
        [arrival(arrive_time="12:10"), arrival(arrive_time="12:40", description="週五停駛")],
        "綜二館",
        "上山",
        now=NOON,
        **BOUNDS,
    )
    rows = body_text(container["contents"][0])
    assert rows[0] == "預計 12:10 到站"
    assert timetable_rows(container["contents"][0]) == [["校門發車", "12:05"]]


# ─────────────────────── 沒有車的三種情況 ───────────────────────


@pytest.mark.parametrize(
    "hour, minute, state",
    [
        (0, 30, "before_first"),
        (5, 30, "before_first"),
        # 首末班之間卻沒有車可顯示：即時查詢和班表對不上，不能說末班已過
        (7, 45, "unknown"),
        (23, 29, "after_last"),
        (23, 50, "after_last"),
    ],
)
def test_service_state_separates_not_yet_running_from_finished(hour, minute, state):
    moment = datetime(2026, 10, 23, hour, minute)
    assert service_state("07:31", "23:29", moment) == state


def test_no_buses_before_the_last_one_is_unknown_and_suggests_nothing_for_tomorrow():
    """即時查詢沒車、班表卻說還沒到末班：不說「末班車已過」，也不推薦明天。"""
    bubble = bus_reply([], "綜二館", "上山", now=NOON, **BOUNDS)
    rows = [item["text"] for item in bubble["body"]["contents"] if item["type"] == "text"]
    assert rows == ["暫時查不到班次"]


def test_missing_timetable_is_reported_as_no_service_not_as_a_finished_day():
    assert service_state(None, None, NOON) == "no_service"


@pytest.mark.parametrize(
    "state, headline, extra",
    [
        ("after_last", "末班車已過", {"next_time": "08:49"}),
        ("before_first", "尚未發車", {"today_time": "07:31"}),
        ("no_service", "今日無班次", {}),
        ("suspended", "今日剩餘班次停駛", {"next_time": "08:49"}),
        ("no_runs", "沒有班次", {}),
        ("unknown", "暫時查不到班次", {}),
    ],
)
def test_no_bus_bubble_says_which_kind_of_nothing_it_is(state, headline, extra):
    bubble = no_bus_bubble("綜二館", "下山", state=state, **extra)
    rows = [item["text"] for item in bubble["body"]["contents"] if item["type"] == "text"]
    assert rows[0] == headline
    assert bubble["header"]["contents"][0]["text"] == "綜二館 · 下山"


def test_early_morning_shows_the_first_departure_instead_of_a_huge_countdown():
    """決策 B：清晨不是「還有 421 分鐘」，而是「尚未發車 · 今日首班」。"""
    container = bus_reply(
        [arrival(arrive_time="07:31")],
        "綜二館",
        "下山",
        now=datetime(2026, 10, 23, 0, 30),
        **BOUNDS,
    )
    assert container["type"] == "bubble"
    rows = [item["text"] for item in container["body"]["contents"] if item["type"] == "text"]
    assert rows[0] == "尚未發車"
    assert "07:31" in rows[1]


def test_finished_notice_never_prints_a_last_departure_that_has_not_happened():
    """剩餘班次全停駛：末班其實還沒到，不能說「已過」也不能印出那個時間。"""
    bubble = bus_reply(
        [arrival(arrive_time="23:29", description="週五停駛")],
        "綜二館",
        "下山",
        now=datetime(2026, 10, 23, 23, 3),
        **BOUNDS,
    )
    rows = [item["text"] for item in bubble["body"]["contents"] if item["type"] == "text"]
    assert rows[0] == "今日剩餘班次停駛"
    assert not any("23:29" in row for row in rows)
    assert rows[-1] == "明日首班 08:49"


def test_every_departure_suspended_is_reported_as_suspended_not_as_a_missed_last_bus():
    """末班車其實還沒到，只是今天不開；「末班車已過」會讓人以為自己錯過了。

    也不說「今日無班次」：早上可能有車開過，停駛的只是剩下的班次。
    """
    container = bus_reply([arrival(description="週五停駛")], "綜二館", "下山", now=NOON, **BOUNDS)
    assert container["type"] == "bubble"
    rows = [item["text"] for item in container["body"]["contents"] if item["type"] == "text"]
    assert rows[0] == "今日剩餘班次停駛"
    assert "08:49" in rows[-1]


def test_suspended_departures_do_not_hide_the_ones_behind_them():
    """先截斷再過濾的話，前幾班剛好都停駛就會誤判成沒有車。"""
    arrivals = [
        arrival(arrive_time="12:10", description="週五停駛"),
        arrival(arrive_time="12:20", description="週五停駛"),
        arrival(arrive_time="12:30"),
    ]
    container = bus_reply(arrivals, "綜二館", "上山", limit=2, now=NOON, **BOUNDS)
    assert container["type"] == "carousel"
    assert body_text(container["contents"][0])[0] == "預計 12:30 到站"


def test_limit_applies_per_line_so_a_frequent_line_does_not_hide_the_others():
    """平日綜二館上山：前五班常常全是紅線，綠線、南大專車卻在後面幾班就有。"""
    arrivals = [arrival(arrive_time=f"12:{minute}0", line="main_red") for minute in range(1, 6)]
    arrivals += [
        arrival(arrive_time="12:55", line="main_green"),
        arrival(arrive_time="12:58", line="nanda_route_2"),
    ]
    container = bus_reply(arrivals, "綜二館", "上山", limit=2, now=NOON, **BOUNDS)
    titles = [card["header"]["contents"][0]["text"] for card in container["contents"]]
    assert titles == [CARD_ROUTE_LABEL[key] for key in ("red", "green", "blue")]
    assert timetable_rows(container["contents"][0])[1] == ["本站後續到站", "12:20"]


def test_limit_counts_departures_that_actually_run():
    arrivals = [arrival(arrive_time=f"12:{minute}0") for minute in range(1, 6)]
    arrivals[0]["description"] = "週五停駛"
    container = bus_reply(arrivals, "綜二館", "上山", limit=2, now=NOON, **BOUNDS)
    rows = body_text(container["contents"][0])
    assert rows[0] == "預計 12:20 到站"
    assert timetable_rows(container["contents"][0])[1] == ["本站後續到站", "12:30"]


def test_a_named_service_day_is_shown_as_a_timetable_not_judged_against_today():
    """查「平日」時，現在幾點和今天星期幾都不是判斷依據。"""
    container = bus_reply(
        [arrival(arrive_time="07:31")],
        "綜二館",
        "下山",
        today_only=False,
        now=datetime(2026, 10, 23, 0, 30),  # 凌晨，today_only 時會判成尚未發車
        first_time=None,
        last_time=None,
    )
    assert container["type"] == "carousel"
    assert "還有" not in str(container)


def test_a_named_service_day_keeps_departures_suspended_on_another_weekday():
    """「週六停駛」不該因為今天是星期五就被濾掉。"""
    container = bus_reply(
        [arrival(description="週五停駛")],
        "綜二館",
        "下山",
        today_only=False,
        now=NOON,
        first_time=None,
        last_time=None,
    )
    assert container["type"] == "carousel"


def test_real_departures_win_over_the_inferred_state():
    container = bus_reply([arrival()], "綜二館", "上山", now=NOON, **BOUNDS)
    assert container["type"] == "carousel"


# ─────────────────────── 選單與選方向 ───────────────────────


def test_menu_fits_five_options_on_one_card_without_scrolling():
    bubble = bus_menu_bubble()
    buttons = [item for item in bubble["body"]["contents"] if "action" in item]
    assert [button["action"]["label"] for button in buttons] == [
        "查校巴到站",
        "校巴公告",
        "校本部路線圖",
        "南大專車路線圖",
        "NTHUMods 公車查詢",
    ]
    assert buttons[0]["backgroundColor"] == FLEX_THEME["colors"]["brand"]
    assert buttons[1]["backgroundColor"] == FLEX_THEME["colors"]["surface"]
    assert buttons[-1]["contents"][0]["text"].endswith("↗")
    assert bubble["header"]["contents"][1]["text"] == "想查什麼？"
    assert buttons[-1]["action"]["type"] == "uri"


def test_unified_menu_and_direction_flow_are_bilingual():
    bubble = bus_menu_bubble(expanded=True, lang="en")
    buttons = [item for item in bubble["body"]["contents"] if "action" in item]
    labels = [button["action"]["label"] for button in buttons]
    assert labels == ["Campus Shuttle", "Hsinchu City Bus", "Howtai 2011", "YouBike"]
    assert all("lang=en" in button["action"]["data"] for button in buttons)
    assert "footer" not in bubble

    assert direction_title("en") == direction_bubble("en")["header"]["contents"][0]["text"]


def test_arrival_cards_translate_fixed_ui_copy_but_keep_source_notes():
    card = cards([arrival(description="週五停駛")])[0]
    card_en = bus_arrival_carousel(
        [arrival(description="週五停駛")], "綜二館", "Uphill", NOON, lang="en"
    )["contents"][0]
    rows = body_text(card_en)
    assert card["header"]["contents"][0]["text"] == CARD_ROUTE_LABEL["red"]
    assert card_en["header"]["contents"][0]["text"] == "Red line"
    assert rows[0] == "Arrives at 12:10"
    assert any("In 10 min" in row and "Mid-size shuttle" in row for row in rows)
    assert timetable_rows(card_en) == [["Departs Campus Gate", "12:05"]]
    assert "Based on schedule" in card_en["header"]["contents"][1]["text"]
    assert "週五停駛" in rows


def test_the_notification_line_shows_the_title_not_the_whole_card():
    """altText 只有一行。整張卡塞進去會被截斷，其他卡也都只放標題。"""
    for lang in ("zh", "en"):
        alt = direction_title(lang)
        assert "\n" not in alt
        assert len(alt) <= 30
        assert alt == direction_bubble(lang)["header"]["contents"][0]["text"]


def test_each_line_gets_its_own_colour_block_not_one_crowded_row():
    """三個顏色擠在一行反而分不出來，所以一條線一個色塊。"""
    blocks = direction_bubble()["body"]["contents"][1]["contents"]
    assert len(blocks) == 3
    for block, family in zip(blocks, ("red", "green", "blue"), strict=True):
        assert block["backgroundColor"] == FLEX_THEME["routes"][family]["tint"]
        assert block["contents"][0]["color"] == FLEX_THEME["routes"][family]["ink"]
        assert FLEX_THEME["routes"][family]["label"] in block["contents"][0]["text"]


def test_direction_card_warns_that_national_holidays_follow_announcements():
    """資料沒有國定假日：班表會照平日顯示，要讓人知道該去看公告。"""
    rows = [item for item in direction_bubble()["body"]["contents"] if item["type"] == "text"]
    assert any("國定假日" in row["text"] and "校巴公告" in row["text"] for row in rows)


def test_direction_actions_live_only_in_the_quick_reply():
    """同一組動作放卡上又放 Quick Reply，手機上會出現兩次。"""
    message = bus.select_route(SimpleNamespace(params={}))[-1]
    assert message.type == "flex"
    assert message.contents.footer is None
    # 前兩顆是方向，後面是相關連結與返回 —— 它們都只在 Quick Reply 裡。
    assert [item.action.data for item in message.quick_reply.items[:2]] == [
        encode("shuttle.stops", "zh", direction="up"),
        encode("shuttle.stops", "zh", direction="down"),
    ]


async def test_english_direction_actions_preserve_language_and_filters():
    intro, message = await bus.command_handler.process_message(
        "@transport/shuttle route=main day=weekend", None
    )
    assert "uphill or downhill" in intro.text
    actions = [item.action for item in message.quick_reply.items]
    assert actions[0].display_text == "I’m heading uphill."
    assert [action.label for action in actions[:2]] == [
        "⬆️ Uphill · TSMC",
        "⬇️ Downhill · N Gate",
    ]
    assert actions[-1].label == "Transport menu"
    assert all(len(action.label) <= 20 for action in actions)
    assert actions[0].data == encode(
        "shuttle.stops", "en", direction="up", route="main", day="weekend"
    )


def test_direction_quick_replies_name_where_each_one_goes():
    message = bus.select_route(SimpleNamespace(params={}))[-1]
    labels = [item.action.label for item in message.quick_reply.items]
    assert labels[:2] == ["⬆️ 我要上山（台積館/南大校區）", "⬇️ 我要下山（北校門/綜二）"]
    assert all(len(label) <= 20 for label in labels)


async def test_stop_selection_stays_a_quick_reply_only():
    """八個站做成卡片的話，手機上會同時出現八列的卡和八顆晶片。

    同一份清單出現兩次太吵 —— 這一步刻意只留 Quick Reply（LINE 電腦版也會顯示）。
    """
    stops = [{"name": "北校門口"}, {"name": "教育學院大樓&南門停車場"}]
    original = copy.deepcopy(stops)
    with patch.object(bus.nthuapi, "get", new=AsyncMock(return_value=stops)):
        messages = await bus.select_stops(SimpleNamespace(params={"direction": "down"}))
    assert len(messages) == 1
    assert messages[0].type == "text"
    assert [item.action.data for item in messages[-1].quick_reply.items] == [
        encode("shuttle.arrivals", "zh", direction="down", stop="south"),
        encode("shuttle.arrivals", "zh", direction="down", stop="north"),
        encode("transport.shuttle", "zh"),
        encode("transport.open", "zh"),
    ]
    assert stops == original


@pytest.mark.parametrize(
    "minutes, expected",
    [
        (None, "時間未知"),
        (0, "即將進站"),
        (1, "還有 1 分鐘"),
        (59, "還有 59 分鐘"),
        (60, "還有 1 小時"),
        (110, "還有 1 小時 50 分"),
        (363, "還有 6 小時 3 分"),
    ],
)
def test_long_waits_switch_to_hours(minutes, expected):
    """週末班距以小時計，「還有 363 分鐘」沒人會在心裡換算。"""
    assert countdown_text(minutes) == expected


def test_arrival_cards_have_no_buttons_of_their_own():
    """重新整理放在 Quick Reply —— 卡上再放一顆就是同一個動作出現兩次。"""
    assert "footer" not in cards([arrival()])[0]


def test_the_notice_bubble_still_offers_a_way_out():
    bubble = no_bus_bubble("綜二館", "下山", state="no_service", direction="down")
    assert bubble["footer"]["contents"][0]["action"]["data"] == encode(
        "shuttle.stops", "zh", direction="down"
    )


def test_module_menu_replaces_the_generated_carousel_with_one_card():
    intro, message = bus.bus_menu(SimpleNamespace(params={}))
    assert "本汪" in intro.text
    assert message.contents.type == "bubble"


# ─────────────────────── view model ───────────────────────


def detailed_schedule(line="main_red"):
    """Data API 3.0.1 帶 `stop` 查詢的形狀：頂層 `arrive_time` 是到「綜二館」的時間。"""
    return {
        "arrive_time": "08:10",
        "dep_info": {
            "time": "8:05",
            "line": line,
            "dep_stop": "校門",
            "bus_type": "middle-sized_bus",
            "description": "",
        },
        "stops_time": [
            {"stop": "北校門口", "arrive_time": "08:05"},
            {"stop": "綜二館", "arrive_time": "08:10"},
        ],
    }


def test_selected_stop_time_and_canonical_lines_are_preserved_without_mutation():
    schedules = [detailed_schedule("main_red"), detailed_schedule("nanda_route_2")]
    original = copy.deepcopy(schedules)
    result = bus._stop_arrivals(schedules)
    assert [item["line"] for item in result] == ["main_red", "nanda_route_2"]
    assert all(item["dep_time"] == "8:05" and item["arrive_time"] == "08:10" for item in result)
    result[0]["description"] = "changed"
    assert schedules == original


def test_full_stop_sequence_is_carried_for_the_route_preview():
    result = bus._stop_arrivals([detailed_schedule()])
    assert result[0]["stops"] == ["北校門口", "綜二館"]


def test_missing_route_is_not_inferred_from_vehicle_type():
    schedule = detailed_schedule()
    del schedule["dep_info"]["line"]
    result = bus._stop_arrivals([schedule])
    assert result[0]["line"] == ""


def test_the_stop_time_comes_from_the_top_level_arrive_time():
    """`stops_time` 只拿來列站名；到站時間以 API 依 `stop` 算好的頂層欄位為準。"""
    schedule = detailed_schedule()
    schedule["arrive_time"] = "08:11"
    assert bus._stop_arrivals([schedule])[0]["arrive_time"] == "08:11"


def test_missing_arrival_time_is_an_explicit_error():
    schedule = detailed_schedule()
    del schedule["arrive_time"]
    with pytest.raises(ValueError, match="omitted the arrival time"):
        bus._stop_arrivals([schedule])


@pytest.mark.parametrize("response", [None, {}, {"schedules": []}])
def test_invalid_schedule_response_is_an_explicit_error(response):
    with pytest.raises(ValueError, match="Invalid bus schedule response"):
        bus._stop_arrivals(response)


def test_dynamic_text_with_quotes_and_newlines_stays_a_valid_flex_container():
    """Jinja 時代靠跳脫，改成組 dict 後由 SDK 保證；這條守住同一個性質。"""
    container = bus_arrival_carousel(
        [arrival(dep_stop='校門 "A"', description="第一行\n第二行")],
        '校門 "A"',
        "上山",
        NOON,
    )
    assert FlexContainer.from_dict(container).to_dict() == container
    assert len(json.dumps(container, ensure_ascii=False).encode()) <= 30_000


# ─────────────────────── 指令整合 ───────────────────────


async def test_canonical_filters_reach_the_api_without_extra_schedule_requests():
    with (
        patch.object(
            bus.nthuapi, "get", new=AsyncMock(return_value=[detailed_schedule("nanda_route_2")])
        ) as get,
        patch.object(bus, "_day_bounds", new=AsyncMock(return_value=("07:00", "22:00"))),
        patch.object(bus, "datetime") as clock,
    ):
        clock.now.return_value = datetime(2026, 10, 23, 8, 0)
        messages = await bus.query_stop_bus(
            SimpleNamespace(
                params={
                    "stop_name": "綜二館",
                    "route": "nanda",
                    "day": "weekday",
                    "direction": "down",
                    "time": "08:08",
                    "limit": "2",
                }
            )
        )
    get.assert_awaited_once_with(
        "/buses/schedule",
        params={
            "route": "nanda",
            "day": "weekday",
            "direction": "down",
            "time": "08:08",
            "limit": bus.API_FETCH_LIMIT,
            "stop": "綜二館",
            "details": True,
        },
        cache=False,
    )
    card = messages[1].contents.contents[0]
    assert card.header.contents[0].text == CARD_ROUTE_LABEL["blue"]
    assert "綜二館 · 下山" in card.header.contents[1].text


async def test_day_bounds_reuse_the_shared_cache_and_read_the_whole_day():
    """首末班是靜態班表，不該每次查詢都重打一次。"""
    with patch.object(bus.nthuapi, "get", new=AsyncMock(return_value=[detailed_schedule()])) as get:
        bounds = await bus._day_bounds("綜二館", "up", MONDAY)
    assert bounds == ("08:10", "08:10")
    assert "cache" not in get.await_args.kwargs
    assert get.await_args.kwargs["params"]["day"] == "weekday"
    assert get.await_args.kwargs["params"]["limit"] == 200
    # 只要到站時間，不必拿整天每班車的停靠站清單
    assert "details" not in get.await_args.kwargs["params"]


async def test_obsolete_card_filters_do_not_change_the_query():
    with patch.object(bus.nthuapi, "get", new=AsyncMock(return_value=[])) as get:
        await bus.query_stop_bus(
            SimpleNamespace(params={"stop_name": "綜二館", "bus_type": "main", "limits": "99"})
        )
    params = get.await_args_list[0].kwargs["params"]
    assert params["route"] == "all"
    assert params["limit"] == bus.API_FETCH_LIMIT
    assert "bus_type" not in params
    assert "limits" not in params


@pytest.mark.parametrize(
    "params",
    [{"route": "red"}, {"day": "monday"}, {"direction": "left"}, {"limit": "invalid"}],
)
async def test_invalid_bus_filters_are_reported_without_calling_api(params):
    with patch.object(bus.nthuapi, "get", new=AsyncMock()) as get:
        messages = await bus.query_stop_bus(
            SimpleNamespace(params={"stop_name": "綜二館", **params})
        )
    get.assert_not_awaited()
    assert messages[0].type == "text"


async def test_missing_stop_name_is_reported_without_calling_api():
    with patch.object(bus.nthuapi, "get", new=AsyncMock()) as get:
        messages = await bus.query_stop_bus(SimpleNamespace(params={}))
    get.assert_not_awaited()
    assert messages[0].type == "text"


async def test_day_bounds_skip_runs_suspended_on_that_day():
    """週五的「今日首班」不能是週五停駛的那班；其他天照算。"""
    schedules = [
        {"arrive_time": "07:20", "description": "週五停駛"},
        {"arrive_time": "07:40", "description": ""},
        {"arrive_time": "23:25", "description": "週五停駛"},
        {"arrive_time": "22:00", "description": ""},
    ]
    with patch.object(bus.nthuapi, "get", new=AsyncMock(return_value=schedules)):
        assert await bus._day_bounds("綜二館", "up", FRIDAY) == ("07:40", "22:00")
        assert await bus._day_bounds("綜二館", "up", MONDAY) == ("07:20", "23:25")


async def test_day_bounds_report_a_failed_lookup_apart_from_an_empty_day():
    """查不到和那天真的沒車是兩回事 —— 混在一起會把 API 故障說成「今日無班次」。"""
    with patch.object(bus.nthuapi, "get", new=AsyncMock(side_effect=ValueError("down"))):
        assert await bus._day_bounds("綜二館", "up", MONDAY) is None
    with patch.object(bus.nthuapi, "get", new=AsyncMock(return_value=[])):
        assert await bus._day_bounds("綜二館", "up", MONDAY) == (None, None)
    # 沒有頂層 arrive_time（舊版 API）也是查不到，不是沒車
    with patch.object(bus.nthuapi, "get", new=AsyncMock(return_value=[{"dep_info": {}}])):
        assert await bus._day_bounds("綜二館", "up", MONDAY) is None


def test_a_failed_timetable_lookup_does_not_claim_the_day_has_no_buses():
    bubble = bus_reply(
        [],
        "綜二館",
        "下山",
        hours_known=False,
        first_time=None,
        last_time=None,
        now=NOON,
    )
    rows = [row["text"] for row in bubble["body"]["contents"] if row["type"] == "text"]
    assert rows[0] == "暫時查不到班次"
    assert "今日" not in rows[0] and "沒有" not in rows[0]


def test_an_empty_named_day_says_there_are_no_buses_without_talking_about_today():
    """指定營運日的班表查到了、只是空的：那是事實，不是「查不到」。"""
    bubble = bus_reply(
        [],
        "綜二館",
        "下山",
        today_only=False,
        first_time=None,
        last_time=None,
        now=NOON,
    )
    rows = [row["text"] for row in bubble["body"]["contents"] if row["type"] == "text"]
    assert rows[0] == "沒有班次"
    assert "今日" not in rows[0]


async def test_invalid_schedule_is_logged_and_reported_by_command_handler():
    from src.app.handlers.command_handler import command_handler
    from src.app.handlers.command_handler import logger as command_logger

    schedule = detailed_schedule()
    del schedule["arrive_time"]
    with (
        patch.object(bus.nthuapi, "get", new=AsyncMock(return_value=[schedule])),
        patch.object(command_logger, "error") as error,
    ):
        result = await command_handler.process_message("@公車/校巴到站 stop_name=台積館", "user")
    error.assert_called_once()
    assert result == "處理訊息時發生錯誤，請稍後再試。"


async def test_all_directions_are_labeled_and_route_is_preserved():
    with (
        patch.object(bus.nthuapi, "get", new=AsyncMock(return_value=[detailed_schedule()])) as get,
        patch.object(bus, "datetime") as clock,
    ):
        clock.now.return_value = datetime(2026, 10, 23, 8, 0)
        messages = await bus.query_stop_bus(
            SimpleNamespace(
                params={
                    "stop_name": "綜二館",
                    "direction": "all",
                    "route": "main",
                    "limit": "1",
                }
            )
        )
    assert "雙向" in messages[0].text
    params = get.await_args_list[0].kwargs["params"]
    assert params["route"] == "main"
    assert params["limit"] == bus.API_FETCH_LIMIT


async def test_announcements_come_from_the_bus_board_not_the_catch_all_one():
    """事務組「最新公告」混著垃圾清運與環境消毒，公車有自己的看板。"""
    with patch.object(
        bus.announcecrawler, "get", new=AsyncMock(return_value=[SimpleNamespace()])
    ) as get:
        await bus.bus_announce(SimpleNamespace(params={}))
    get.assert_awaited_once_with(
        "事務組", "校園公車暨巡迴公車公告", alttext="校巴公告", intro="本汪幫你整理了校巴公告！"
    )


@pytest.mark.parametrize(
    "command",
    ["@公車/校巴", "@公車/校巴 day=weekday", "@公車/校巴 day=weekday direction=up"],
)
async def test_the_direction_card_always_offers_a_way_out(command, monkeypatch):
    monkeypatch.setenv("TRANSPORT_ENABLED", "true")
    """從班表按「平日班表」會落回這張卡 —— 那條路徑上沒有人補 Quick Reply，
    使用者會卡在只有上山下山的畫面。"""
    from src.app.handlers.command_handler import command_handler

    messages = await command_handler.process_message(command, "test")
    labels = [item.action.label for item in messages[-1].quick_reply.items]
    assert labels[:2] == ["⬆️ 我要上山（台積館/南大校區）", "⬇️ 我要下山（北校門/綜二）"]
    assert "返回交通" in labels
    assert "校巴公告" in labels


async def test_choosing_a_timetable_then_a_direction_keeps_the_timetable(monkeypatch):
    """選了平日再選方向，班表設定不能丟 —— 否則回到今日班次。"""
    from src.app.handlers.command_handler import command_handler

    monkeypatch.setenv("TRANSPORT_ENABLED", "true")

    messages = await command_handler.process_message("@公車/校巴 day=weekday", "test")
    uphill = messages[-1].quick_reply.items[0].action.data
    assert "day=weekday" in uphill and "direction=up" in uphill


def test_card_titles_name_the_thing_not_the_instruction():
    """其他卡的標題都是名詞（校園交通、校巴班表、新竹市公車），只有這張是句子。

    指引句移到內文，標題和入口按鈕用同一個名字（校園公車），點進去才對得上。
    """
    for lang, expected in (("zh", "校園公車"), ("en", "Campus Shuttle")):
        card = direction_bubble(lang)
        assert card["header"]["contents"][0]["text"] == expected
        guidance = card["body"]["contents"][0]["text"]
        assert "選方向" in guidance or "Choose a direction" in guidance
