"""Generate the offline gallery from production builders, with synthetic API data."""

import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from linebot.v3.messaging import FlexContainer, FlexMessage  # noqa: E402

from src.app.handlers.command_handler import command_handler  # noqa: E402
from src.core.locale import current_locale  # noqa: E402
from src.infrastructure.transport.tdx import TransportUnavailable  # noqa: E402
from src.modules import dining  # noqa: E402
from src.modules.bus import bus, transport  # noqa: E402
from src.modules.library import library  # noqa: E402
from src.utils import announcecrawler  # noqa: E402
from templates.messages import help_message, open_web_chat, system_message  # noqa: E402
from templates.messages.bus_message import no_bus_bubble  # noqa: E402
from templates.messages.friend_message import friend_message  # noqa: E402
from templates.messages.onboarding_message import progress_message  # noqa: E402

OUTPUT = ROOT / "frontend" / "flex-preview-data.js"
PREVIEW_LIFF_ID = "0000000000-preview"


def _bus_schedule(stop: str, arrive_time: str, **departure) -> dict:
    return {
        "arrive_time": arrive_time,
        "dep_info": departure,
        "stops_time": [{"stop": stop, "arrive_time": arrive_time}],
    }


async def build_samples() -> list[dict]:
    samples = []

    def add(key, title, description, messages):
        samples.append(
            {
                "id": key,
                "title": title,
                "description": description,
                "messages": [message.to_dict() for message in messages if message.type == "flex"],
            }
        )

    for lang in ("zh", "en"):
        token = current_locale.set(lang)
        try:
            add(
                "ai" if lang == "zh" else "ai-en",
                "AI 網頁對話" if lang == "zh" else "Open web chat",
                "示例 LIFF ID 保留語言、問題與對話參數。",
                [
                    open_web_chat(
                        PREVIEW_LIFF_ID,
                        "明天早上從校本部到南大，要在哪裡搭校巴？",
                        session_key="preview",
                    )
                ],
            )
            add(
                "quest" if lang == "zh" else "quest-en",
                "新手任務進度" if lang == "zh" else "Getting started checklist",
                "已完成第一項。下一個任務的 payload 保留語言與進度。",
                [progress_message({"bus"})],
            )
            entries = [
                {"title": f"圖書館公告（示範）{i}", "pubDate": "2026-10-04"} for i in range(11)
            ]
            with patch.object(library.nthuapi, "get", AsyncMock(return_value=entries)):
                for page in (1, 2):
                    add(
                        f"news-{lang}-{page}",
                        (
                            f"圖書館消息 · 第 {page} 頁"
                            if lang == "zh"
                            else f"Library news · Page {page}"
                        ),
                        "公告標題保留來源原文，分頁控制使用目前語言。",
                        await command_handler.process_message(
                            f"@圖書館/rss type=news page={page}", "preview"
                        ),
                    )
            with (
                patch.object(transport, "transport_enabled", return_value=True),
                patch.object(
                    transport.tdx, "bus_arrivals", AsyncMock(side_effect=TransportUnavailable)
                ),
            ):
                add(
                    f"transport-city-error-{lang}",
                    "市公車連線異常" if lang == "zh" else "City bus unavailable",
                    "即時服務中斷時，仍可更新、選擇備援路線或返回站點選單。",
                    await command_handler.process_message(
                        "@公車/交通市公車 stop=nanda direction=0", "preview"
                    ),
                )
        finally:
            current_locale.reset(token)
    add(
        "friends",
        "加入與分享",
        "不依賴外部 QR 圖。兩個按鈕分別負責加好友與分享邀請文字。",
        [friend_message()],
    )
    add(
        "bus-menu",
        "公車選單",
        "五個選項收在一張卡，不必左右滑；最後一項會跳出 LINE。",
        bus.bus_menu(SimpleNamespace(params={}), expanded=False),
    )
    with (
        patch.object(transport, "transport_enabled", return_value=True),
        patch.object(bus, "transport_enabled", return_value=True),
    ):
        add(
            "transport-entry",
            "交通資訊入口",
            "從既有公車選單進入四項交通查詢。",
            bus.bus_menu(SimpleNamespace(params={}), expanded=True),
        )
        for lang in ("zh", "en"):
            add(
                f"transport-{lang}",
                "交通資訊" if lang == "zh" else "Transport",
                "四個主要入口，中英文操作層級一致。",
                await command_handler.process_message(f"@公車/交通 lang={lang}", "preview"),
            )
        transport_now = datetime(2026, 12, 8, 12, 0, tzinfo=transport.TZ)
        with (
            patch.object(
                transport.tdx,
                "bikes",
                new=AsyncMock(
                    return_value=(
                        [
                            {"StationUID": "preview", "StationName": {"Zh_tw": "清華大學(北校門)"}},
                            {
                                "StationUID": "snackbar",
                                "StationName": {"Zh_tw": "清華大學(小吃部)"},
                            },
                            {"StationUID": "delta", "StationName": {"Zh_tw": "清華大學(台達館)"}},
                        ],
                        [
                            {
                                "StationUID": "preview",
                                "ServiceStatus": 1,
                                "AvailableRentBikes": 0,
                                "AvailableReturnBikes": 8,
                                "UpdateTime": transport_now.isoformat(),
                            },
                            {
                                "StationUID": "snackbar",
                                "ServiceStatus": 1,
                                "AvailableRentBikes": 9,
                                "AvailableReturnBikes": 5,
                                "UpdateTime": transport_now.isoformat(),
                            },
                            {
                                "StationUID": "delta",
                                "ServiceStatus": 1,
                                "AvailableRentBikes": 4,
                                "AvailableReturnBikes": 2,
                                "UpdateTime": transport_now.isoformat(),
                            },
                        ],
                    )
                ),
            ),
            patch.object(transport, "datetime") as clock,
        ):
            clock.now.return_value = transport_now
            add(
                "transport-bike",
                "YouBike 四站",
                "同卡比較四站可借、可還及資料缺漏。",
                await command_handler.process_message("@公車/交通YouBike lang=en", "preview"),
            )
        with (
            patch.object(
                transport.tdx,
                "bus_arrivals",
                new=AsyncMock(
                    return_value=[
                        {
                            "RouteName": {"Zh_tw": "83", "En": "83"},
                            "Direction": 0,
                            "StopStatus": 0,
                            "EstimateTime": 180,
                            "SrcUpdateTime": transport_now.isoformat(),
                        },
                        {
                            "RouteName": {"Zh_tw": "72", "En": "72"},
                            "Direction": 0,
                            "StopStatus": 1,
                            "SrcUpdateTime": transport_now.isoformat(),
                        },
                    ]
                ),
            ),
            patch.object(transport, "datetime") as clock,
        ):
            clock.now.return_value = transport_now
            add(
                "transport-city",
                "新竹市公車 · TDX",
                "依 ETA 排序的市公車路線與方向。",
                await command_handler.process_message(
                    "@公車/交通市公車 lang=en stop=nanda direction=0", "preview"
                ),
            )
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
        arrivals = [
            {
                "StopUID": f"{direction}-{sequence}",
                "StopSequence": sequence,
                "StopName": {"Zh_tw": zh, "En": en},
                "Direction": direction,
                "StopStatus": 0,
                "EstimateTime": seconds,
                "SrcUpdateTime": transport_now.isoformat(),
            }
            for direction, stop_names in coach_stops.items()
            for sequence, ((zh, en), seconds) in enumerate(
                zip(stop_names, (720, 540, 360, 180, 60, 0), strict=False), start=1
            )
        ]
        for direction, lang in (("1", "en"), ("0", "zh")):
            with (
                patch.object(transport.tdx, "bus_arrivals", AsyncMock(return_value=arrivals)),
                patch.object(transport, "datetime") as clock,
            ):
                clock.now.return_value = transport_now
                add(
                    f"transport-coach-{direction}",
                    "豪泰 · " + ("往臺北" if direction == "1" else "往新竹"),
                    "主線全部站，各站獨立顯示下一班。",
                    await command_handler.process_message(
                        f"@公車/交通客運 direction={direction} lang={lang}", "preview"
                    ),
                )
    add(
        "library-en",
        "Library",
        "英文圖書館選單。",
        await command_handler.process_message("@圖書館 lang=en", "preview"),
    )
    with patch.object(
        library.nthuapi, "get", AsyncMock(return_value=[{"zonename": "總館", "count": 0}])
    ):
        add(
            "library-spaces-en",
            "Library spaces",
            "英文查詢結果含更新及返回。",
            await command_handler.process_message("@圖書館/空間狀況 lang=en", "preview"),
        )
    add(
        "bus-none",
        "公車 · 沒有車的三種情況",
        "寫死「末班車已過」在清晨會變成假資訊，所以分成三種說法。",
        [
            FlexMessage(
                alt_text=alt,
                contents=FlexContainer.from_dict(
                    no_bus_bubble("綜二館", "下山", state=state, **extra)
                ),
            )
            for state, alt, extra in [
                ("after_last", "末班車已過", {"next_time": "08:49"}),
                ("before_first", "尚未發車", {"today_time": "07:31"}),
                ("no_service", "今日無班次", {}),
                ("suspended", "今日剩餘班次停駛", {"next_time": "08:49"}),
            ]
        ],
    )

    with (
        patch.object(
            bus.nthuapi,
            "get",
            new=AsyncMock(
                return_value=[
                    _bus_schedule(
                        "校門口",
                        "08:10",
                        bus_type="large-sized_bus",
                        line="main_red",
                        dep_stop="校門口",
                        time="08:00",
                        description="往南大校區",
                    ),
                    _bus_schedule(
                        "校門口",
                        "08:25",
                        bus_type="middle-sized_bus",
                        line="main_green",
                        dep_stop="校門口",
                        time="08:15",
                        description="經綜二館",
                    ),
                    _bus_schedule(
                        "校門口",
                        "08:40",
                        bus_type="route_83",
                        line="nanda_route_1",
                        dep_stop="清華大學",
                        time="08:30",
                        description="示範班次，非即時資訊",
                    ),
                ]
            ),
        ),
        patch.object(bus, "_day_bounds", new=AsyncMock(return_value=("07:00", "22:00"))),
        patch.object(bus, "datetime") as clock,
    ):
        clock.now.return_value = datetime(2026, 10, 4, 8, 0)
        messages = await bus.query_stop_bus(
            SimpleNamespace(params={"stop_name": "校門口", "direction": "up"})
        )
    add(
        "bus",
        "公車到站",
        "紅／綠／藍標籤搭配路線文字，不只靠顏色辨識。藍線保留南大路線一／二。時間皆為示範資料。",
        messages,
    )
    for key, line, vehicle, title in [
        ("bus-red", "main_red", "middle-sized_bus", "紅線 · 校本部"),
        ("bus-green", "main_green", "middle-sized_bus", "綠線 · 校本部"),
        ("bus-blue", "nanda_route_2", "large-sized_bus", "藍線 · 南大路線二"),
        ("bus-unknown", "", "large-sized_bus", "路線待確認"),
    ]:
        with (
            patch.object(
                bus.nthuapi,
                "get",
                new=AsyncMock(
                    return_value=[
                        _bus_schedule(
                            "綜二館",
                            "09:10",
                            bus_type=vehicle,
                            line=line,
                            dep_stop="北校門口",
                            time="09:00",
                            description="示範班次",
                        )
                    ]
                ),
            ),
            patch.object(bus, "_day_bounds", new=AsyncMock(return_value=("07:00", "22:00"))),
            patch.object(bus, "datetime") as clock,
        ):
            clock.now.return_value = datetime(2026, 10, 4, 8, 0)
            messages = await bus.query_stop_bus(
                SimpleNamespace(params={"stop_name": "綜二館", "direction": "up"})
            )
        add(key, title, "依實際路線欄位呈現；未提供路線時不依車種猜測。", messages)

    with patch.object(
        library.nthuapi,
        "get",
        new=AsyncMock(
            return_value=[
                {"zonename": "總館 · 個人研究小間", "count": 12},
                {"zonename": "總館 · 團體討論室", "count": 0},
                {"zonename": "人社分館 · 閱讀區", "count": 8},
                {"zonename": "南大分館 · 團體視聽室（長名稱示例）", "count": 3},
            ]
        ),
    ):
        messages = await library.lib_space_flex_message(SimpleNamespace(params={}))
    add(
        "library",
        "圖書館空間",
        "數字右對齊，長名稱可換行；0 仍明確顯示，不誤認為資料缺失。",
        messages,
    )

    info = library.env.get_template("library_info.json.jinja").render(
        data={
            "今日日期": "2026 年 10 月 04 日（示範）",
            "總館開館": "08:00–22:00",
            "人社開館": "09:00–17:00",
            "南大開館": "休館",
        }
    )
    add(
        "hours",
        "圖書館資訊模板",
        "既有開館資訊模板也沿用同一套色票；目前沒有對應的上線指令。",
        [FlexMessage(alt_text="圖書館資訊", contents=FlexContainer.from_json(info))],
    )

    with patch.object(
        dining.nthuapi,
        "get",
        new=AsyncMock(
            return_value=[
                {
                    "building": "水木生活中心",
                    "restaurants": [
                        {
                            "area": "水木生活中心",
                            "name": "示範餐廳",
                            "note": "營業時間以店家公告為準",
                            "phone": "03-571-5131",
                            "image": None,
                            "schedule": {"sunday": "11:00–19:00"},
                        }
                    ],
                }
            ]
        ),
    ):
        messages = await dining.weekend_restaurants_command(
            SimpleNamespace(params={"schedule": "sunday"})
        )
    add(
        "dining",
        "餐廳資訊",
        "舊制輪播轉為 Flex，保留電話、地圖、日期篩選與所有指令。餐廳為示範資料。",
        messages,
    )

    with patch.object(
        announcecrawler.nthuapi,
        "get",
        new=AsyncMock(
            return_value=[
                {
                    "title": "最新公告",
                    "language": "zh-tw",
                    "articles": [
                        {
                            "title": "校園交通調整公告（示範）",
                            "date": "2026-10-04",
                            "link": "https://www.nthu.edu.tw/",
                        }
                    ],
                }
            ]
        ),
    ):
        message = await announcecrawler.get("事務組", "最新公告")
    add(
        "announcements",
        "公告",
        "標題、發布日期、原文入口使用和其他資訊卡相同的層級。內容為示範資料。",
        [message],
    )

    with patch.object(
        library.nthuapi,
        "get",
        new=AsyncMock(
            return_value=[
                {
                    "title": "圖書館最新消息（示範）",
                    "pubDate": "2026-10-04",
                    "link": "https://www.lib.nthu.edu.tw/",
                    "image": None,
                }
            ]
        ),
    ):
        messages = await library.rss(SimpleNamespace(params={"type": "news", "page": "1"}))
    add(
        "news",
        "圖書館消息與分頁",
        "消息和分頁確認不再混用舊式 Template；首頁、下一頁等動作保持不變。",
        messages,
    )

    prefixes = [prefix for prefix in command_handler.prefix_to_module_name if prefix != "說明"]
    add(
        "help",
        "使用說明",
        "分段資訊、AI 入口、加入好友與分享都使用共用元件。",
        [help_message(prefixes, PREVIEW_LIFF_ID)],
    )
    add(
        "system",
        "系統訊息",
        "小型通知保留較緊湊的尺寸，但使用同樣的底色、標題與內文。",
        system_message("目前無法取得資料", "請稍後再試，或回到選單重新查詢。"),
    )
    for module, prefix in command_handler.module_name_to_prefix.items():
        if command_handler.has_menu_info(module):
            messages = await command_handler.auto_generate_default_menu(module)
            add(
                f"menu-{module}",
                f"{prefix}選單",
                "實際註冊的功能與按鈕；預覽只顯示指令，不會送出 LINE 訊息。",
                messages,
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
