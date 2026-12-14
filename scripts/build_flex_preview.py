"""Generate the offline gallery from production builders, with synthetic API data."""

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from linebot.v3.messaging import FlexContainer, FlexMessage  # noqa: E402

from chatbot.app.handlers.command_handler import command_handler  # noqa: E402
from chatbot.app.handlers.postbacks import decode  # noqa: E402
from chatbot.core.locale import choice_text, current_locale, ui  # noqa: E402
from chatbot.modules import dining  # noqa: E402
from chatbot.modules import help as help_module  # noqa: E402
from chatbot.modules.bus import bus, transport  # noqa: E402
from chatbot.modules.library import library  # noqa: E402
from chatbot.templates.messages import help_message, open_web_chat, system_message  # noqa: E402
from chatbot.templates.messages.bus_message import no_bus_bubble  # noqa: E402
from chatbot.templates.messages.library_message import library_info_bubble  # noqa: E402
from chatbot.templates.messages.onboarding_message import welcome_messages  # noqa: E402
from chatbot.utils import nthuapi  # noqa: E402

OUTPUT = ROOT / "flex-preview" / "flex-preview-data.js"
PREVIEW_LIFF_ID = "0000000000-preview"


NOW = datetime(2026, 12, 8, 12, 0, tzinfo=transport.TZ)


class PreviewClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)


def shuttle(line, minute, note="", vehicle="large-sized_bus"):
    return {
        "arrive_time": f"12:{minute:02d}",
        "dep_info": {
            "line": line,
            "time": f"12:{minute - 5:02d}",
            "dep_stop": "北校門口",
            "description": note,
            "bus_type": vehicle,
        },
        "stops_time": [{"stop": name} for name in ("北校門口", "綜二館", "台積館")],
    }


def bike_data():
    return [
        {
            "station_id": transport.BIKE_STOPS[uid][0],
            "status": "live",
            "available_rent_bikes": bikes,
            "available_return_bikes": docks,
            "source_updated_at": NOW.isoformat(),
            "is_fresh": True,
        }
        for uid, bikes, docks in [("north", 0, 8), ("snackbar", 9, 5), ("delta", 4, 2)]
    ]


def coach_data():
    coach_stops = {
        1: [
            ("新竹轉運站", "Hsinchu Bus Station"),
            ("馬偕醫院", "MacKay Hospital"),
            ("清華大學", "NTHU"),
            ("陽明交大光復路", "NYCU Guangfu Road"),
            ("臺北轉運站", "Taipei Bus Station"),
        ],
        0: [
            ("臺北轉運站", "Taipei Bus Station"),
            ("酒泉重慶路口", "Jiuquan–Chongqing Intersection"),
            ("陽明交大光復路", "NYCU Guangfu Road"),
            ("清華大學", "NTHU"),
            ("馬偕醫院", "MacKay Hospital"),
            ("新竹轉運站", "Hsinchu Bus Station"),
        ],
    }
    return [
        {
            "route_id": "2011",
            "route_name": "2011",
            "direction": direction,
            "stops": [
                {
                    "stop_uid": f"{direction}-{sequence}",
                    "stop_sequence": sequence,
                    "stop_name": zh,
                    "stop_name_en": en,
                    "status": "normal",
                    "estimate_seconds": seconds,
                    "source_updated_at": NOW.isoformat(),
                    "is_fresh": True,
                }
                for sequence, ((zh, en), seconds) in enumerate(
                    zip(stop_names, (720, 540, 360, 180, 60, 0), strict=False), start=1
                )
            ],
        }
        for direction, stop_names in coach_stops.items()
    ]


async def build_samples() -> list[dict]:
    samples = []
    for lang in ("zh", "en"):
        token = current_locale.set(lang)
        try:
            with (
                patch.object(bus, "datetime", PreviewClock),
                patch.object(transport, "datetime", PreviewClock),
                patch.object(library, "datetime", PreviewClock),
                patch.object(bus, "_day_bounds", AsyncMock(return_value=("07:00", "22:00"))),
                patch.object(dining, "_get_today_day_of_week", return_value="weekday"),
            ):
                samples.extend(await language_samples(lang))
        finally:
            current_locale.reset(token)
    return samples


async def language_samples(lang):
    samples = []

    # 模擬上一個選項的 displayText，僅供預覽，不放入 LINE 回覆。
    incoming = {
        "quest": "onboarding.start",
        "quest-bus": "transport.shuttle",
        "quest-library": "library.spaces",
        "quest-dining": "dining.open",
        "jobs": "info.jobs",
        "arts": "info.arts",
        "library": "library.spaces",
        "news-1": "library.news",
        "random": "dining.random",
        "direction": "transport.shuttle",
        "transport": "transport.open",
        "announcements": "shuttle.notices",
        "city-stops": "transport.city",
        "transport-coach": "transport.coach",
        "transport-bike": "transport.bike",
        "friends": "magic.share",
        **{
            f"menu-{name}": f"{name}.open"
            for name in ("info", "library", "affair", "magic", "dining", "menu")
        },
    }

    def add(key, title, description, messages):
        samples.append(
            {
                "id": key if lang == "zh" else f"{key}-en",
                "lang": lang,
                "title": title,
                "description": description,
                "messages": [m.to_dict() for m in messages],
                "userText": choice_text(incoming[key]) if key in incoming else "",
            }
        )

    async def command(key, title, description, query, data=None):
        with patch.object(nthuapi, "get", AsyncMock(return_value=data)):
            messages = await command_handler.process_message(query, "preview")
        add(key, title, description, messages)

    async def notice(key, title, board, article, query):
        await command(
            key,
            title,
            "只採用這批公告中可確認的最新發布日期。",
            query,
            [
                {
                    "title": board,
                    "language": "zh-tw",
                    "articles": [
                        {"title": article, "date": "2026-12-07", "link": "https://www.nthu.edu.tw/"}
                    ],
                }
            ],
        )

    await notice(
        "jobs",
        "校內工讀",
        "校內徵才",
        "【徵才】國立清華大學圖書館招募寒假工讀生，協助整理館藏與讀者服務（收件至 12 月 20 日）",
        "@公佈欄/清華校內工讀",
    )
    schedules = [
        shuttle("main_red", 10),
        shuttle("main_red", 25),
        shuttle("main_red", 40),
        shuttle("main_red", 55),
        shuttle("main_green", 15, "經人社院", "middle-sized_bus"),
        shuttle("nanda_route_1", 20, "搭乘需付費", "route_83"),
    ]
    query = "@公車/校巴到站 stop=general2 direction=up"
    await command("bus", "校巴到站", "每條線一張卡，時間依班表推估。", query, schedules)
    await command(
        "transport-coach",
        "豪泰客運 2011",
        "左右滑看兩個方向，各站顯示下一班。",
        "@公車/交通客運",
        coach_data(),
    )

    welcome = welcome_messages(None)
    add("welcome", "加入好友 · 選擇語言", "雙語自介後，選擇繁體中文或 English。", welcome)
    spaces = [
        {
            "zonename": "總館 · 個人研究小間",
            "zonename_en": "Main Library · Study rooms",
            "count": 12,
        },
        {"zonename": "總館 · 團體討論室", "zonename_en": "Main Library · Group rooms", "count": 0},
        {"zonename": "人社分館 · 閱讀區", "zonename_en": "Humanities · Reading area", "count": 8},
        {
            "zonename": "南大分館 · 團體視聽室（長名稱示例）",
            "zonename_en": "Nanda Campus · Audiovisual rooms",
            "count": 3,
        },
    ]
    await command("library", "圖書館空間", "顯示查詢時間，長名稱換行。", "@圖書館/空間狀況", spaces)

    city = [
        {
            "stop_id": "清大南大校區",
            "stop_name": "清大南大校區",
            "stop_name_en": "Nanda Campus",
            "arrivals": [
                {
                    "route_name": number,
                    "sub_route_name": number,
                    "direction": direction,
                    "status": "normal",
                    "destination": zh,
                    "destination_en": en,
                    "estimate_seconds": seconds,
                    "source_updated_at": NOW.isoformat(),
                    "is_fresh": True,
                    "tracking_url": (
                        f"https://id.hccg.gov.tw/BusStatus/LiveBusMap/{number}-{direction}"
                    ),
                }
                for number, direction, zh, en, seconds in [
                    ("83", 0, "清大南大校區", "Nanda Campus", 180),
                    ("83", 1, "清大北校門", "North Gate", 420),
                    ("72", 0, "火車站", "Train Station", 540),
                ]
            ],
        }
    ]
    await command(
        "transport-city",
        "新竹市公車",
        "全部路線與方向放在大表，路線可開啟新竹通。",
        "@公車/交通市公車 stop=nanda",
        city,
    )
    await command(
        "transport-bike",
        "YouBike",
        "比較四站可借與可還，區分 0 和缺值。",
        "@公車/交通YouBike",
        bike_data(),
    )
    await notice("arts", "藝文活動", "藝文活動", "校園秋季室內樂音樂會", "@公佈欄/清華藝文活動")
    await notice(
        "announcements",
        "校巴公告",
        "校園公車暨巡迴公車公告",
        "期末考週校巴班次調整",
        "@公車/校巴公告",
    )

    entries = [{"title": f"圖書館公告（示範）{i + 1}", "pubDate": "2026-12-07"} for i in range(11)]
    for page in (1, 2):
        await command(
            f"news-{page}",
            f"圖書館消息 · 第 {page} 頁",
            "每頁開場一次，分頁卡緊接在消息後方。",
            f"@圖書館/rss type=news page={page}",
            entries,
        )
    restaurants = [
        {
            "building": "水木生活中心",
            "building_en": "Shui Mu Center",
            "restaurants": [
                {
                    "area": "水木生活中心",
                    "area_en": "Shui Mu Center",
                    "name": "示範餐廳",
                    "name_en": "Sample Cafe",
                    "note": "供應早午餐",
                    "phone": "03-571-5131",
                    "image": None,
                    "schedule": {
                        "weekday": "09:00–19:00",
                        "saturday": "10:00–18:00",
                        "sunday": "11:00–17:00",
                    },
                }
            ],
        }
    ]
    await command("random", "隨機推薦", "可再選一家或回選單。", "@學生餐廳/隨機餐廳", restaurants)
    await command(
        "building",
        "建築餐廳",
        "開場使用選取的建築名稱。",
        "@學生餐廳/建築餐廳 building_name=水木生活中心",
        restaurants,
    )
    for day, label in (
        ("saturday", "週六"),
        ("sunday", "週日"),
        ("weekday", "平日"),
        ("today", "今天"),
    ):
        await command(
            f"dining-{day}",
            f"{label}營業餐廳",
            "依指定日期顯示營業時間。",
            f"@學生餐廳/週末餐廳 schedule={day}",
            restaurants,
        )

    language = next(
        decode(choice.action.data)
        for choice in welcome[1].contents.body.contents[0].contents
        if decode(choice.action.data).lang == lang
    )
    flow = await command_handler.process_message(language, "preview")
    add("quest", "新手任務 · 開始", "依選定語言介紹三個任務。", flow)
    for key, label in [("bus", "校巴"), ("library", "圖書館空間"), ("dining", "學生餐廳與稱號")]:
        task = decode(flow[-1].contents.footer.contents[0].action.data)
        with patch.object(nthuapi, "get", AsyncMock(return_value=spaces)):
            flow = await command_handler.process_message(task, "preview")
        add(
            f"quest-{key}",
            f"新手任務 · {label}",
            "透過上一張卡片的按鈕執行，快速回覆在最後一則。",
            flow,
        )
    await command(
        "friends", "加入與分享", "分享前由使用者選擇好友並確認。", "@神奇海螺/分享清華校園情報員"
    )
    add(
        "ai",
        "AI 網頁對話",
        "示例 LIFF ID 保留語言、問題與對話參數。",
        [
            open_web_chat(
                PREVIEW_LIFF_ID,
                ui(
                    "明天早上從校本部到南大，要在哪裡搭校巴？",
                    "Where can I catch the shuttle to Nanda Campus?",
                ),
                session_key="preview",
            )
        ],
    )
    add(
        "help",
        "使用說明",
        "提問、指令與提醒。",
        [help_message(help_module.visible_prefixes(), PREVIEW_LIFF_ID)],
    )
    await command("transport", "校園交通", "四項交通查詢共用一張選單。", "@公車")
    await command(
        "laundry",
        "洗衣機",
        "選擇宿舍後直接開啟 NTHU Mods 即時洗衣機頁。",
        "@洗衣機",
    )
    await command(
        "sports",
        "體育場館",
        "依場館開啟 NTHU Mods 即時人流與開館資訊。",
        "@體育場館",
    )
    for key, title, path in [
        ("direction", "校巴方向", "校巴"),
        ("timetable", "校巴班表", "校巴班表"),
        ("city-stops", "市公車站點", "交通市公車"),
    ]:
        await command(key, title, "先問需求，再從卡片或快速回覆選擇。", "@公車/" + path)
    for module, prefix in command_handler.module_name_to_prefix.items():
        if (
            command_handler.has_menu_info(module)
            and not command_handler.modules[module].default_menu
        ):
            await command(
                f"menu-{module}", f"{prefix}選單", "點選按鈕查看聊天室會顯示的訊息。", f"@{prefix}"
            )

    with patch.object(nthuapi, "get", AsyncMock(side_effect=ValueError("unavailable"))):
        messages = await command_handler.process_message("@公車/交通市公車 stop=nanda", "preview")
    add("transport-city-error", "市公車連線異常", "服務中斷時仍可重試或返回。", messages)
    await command("empty", "查無公告", "只送空結果提示與返回按鈕。", "@公佈欄/清華校內工讀", [])
    await command(
        "bus-unknown", "校巴路線待確認", "缺少路線時不依車種猜測。", query, [shuttle("", 10)]
    )
    await command(
        "bus-none", "查無班次", "只交代查詢條件，保留重新整理。", query + " day=weekend", []
    )
    for state, alt, extra in [
        ("after_last", "末班車已過", {"next_time": "08:49"}),
        ("before_first", "尚未發車", {"today_time": "07:31"}),
        ("no_service", "今日無班次", {}),
        ("suspended", "今日剩餘班次停駛", {"next_time": "08:49"}),
        ("unknown", "暫時查不到班次", {}),
    ]:
        card = no_bus_bubble("綜二館", ui("下山", "Downhill"), state=state, lang=lang, **extra)
        add(
            f"status-{state}",
            alt,
            "校巴狀態卡樣式。",
            [
                FlexMessage(
                    alt_text=card["body"]["contents"][0]["text"],
                    contents=FlexContainer.from_dict(card),
                )
            ],
        )
    info = library_info_bubble(
        {
            "今日日期": "2026-12-08",
            "總館開館": "08:00–22:00",
            "人社開館": "09:00–17:00",
            "南大開館": ui("休館", "Closed"),
        }
    )
    add(
        "hours",
        "圖書館資訊模板",
        "尚未開放的模板，沒有對應指令。",
        [
            FlexMessage(
                alt_text=ui("圖書館資訊", "Library information"),
                contents=FlexContainer.from_dict(info),
            )
        ],
    )
    add(
        "system",
        "系統訊息",
        "簡短說明問題與下一步。",
        system_message(
            ui("目前無法取得資料", "Data unavailable"),
            ui(
                "請稍後再試，或回到選單重新查詢。", "Please try again later or go back to the menu."
            ),
        ),
    )
    return samples


def write_preview(samples: list[dict]) -> None:
    nodes = []
    indexes = {}

    def encode(value):
        if not isinstance(value, (dict, list)):
            return value
        if isinstance(value, dict):
            node = {key: encode(child) for key, child in value.items()}
        else:
            node = [encode(child) for child in value]
        signature = json.dumps(node, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if signature not in indexes:
            indexes[signature] = len(nodes)
            nodes.append(node)
        return {"$ref": indexes[signature]}

    root = encode(samples)
    payload = json.dumps(nodes, ensure_ascii=False, separators=(",", ":"))
    OUTPUT.write_text(
        "// Generated by scripts/build_flex_preview.py; do not edit.\n"
        "window.FLEX_PREVIEW = (() => {\n"
        f"  const nodes = {payload};\n"
        "  const expand = (value) => {\n"
        "    if (Array.isArray(value)) return value.map(expand);\n"
        "    if (value && typeof value === 'object') {\n"
        "      if (Object.keys(value).length === 1 && '$ref' in value) return expand(nodes[value.$ref]);\n"
        "      return Object.fromEntries(Object.entries(value).map(([key, child]) => [key, expand(child)]));\n"
        "    }\n"
        "    return value;\n"
        "  };\n"
        f"  return expand({json.dumps(root)});\n"
        "})();\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    write_preview(asyncio.run(build_samples()))
    print(OUTPUT)
