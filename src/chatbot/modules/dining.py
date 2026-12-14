import datetime
import random
import re
from urllib.parse import quote, urlencode

from linebot.v3.messaging import (
    CarouselColumn,
    QuickReply,
    QuickReplyItem,
    TextMessage,
    URIAction,
)

from chatbot.app.handlers.command_handler import command_handler
from chatbot.app.handlers.postbacks import button_action
from chatbot.core.locale import message, ui
from chatbot.templates.messages.flex_theme import carousel_message
from chatbot.templates.messages.result_message import MAX_REPLY_MESSAGES, result_reply
from chatbot.utils import nthuapi

DINING_API_ENDPOINT = "/dining"


def dining_back(action="dining.open"):
    return QuickReplyItem(
        action=button_action(
            action,
            ui("返回", "Back") if action != "dining.open" else ui("🏠 回到主選單", "Back to menu"),
        )
    )


def unavailable():
    return [
        TextMessage(
            text=ui(
                "😵‍💫 抱歉，目前無法取得餐廳資料，請稍後再試",
                "Dining data is unavailable. Please try again.",
            ),
            quick_reply=QuickReply(items=[dining_back()]),
        )
    ]


def _normalize_phone_number(phone) -> str | None:
    """
    標準化電話號碼，移除多餘字符並處理台灣常見格式。
    Args:
        phone (str): 電話號碼。
    Returns:
        str: 標準化後的電話號碼，若格式錯誤則回傳 None。
    """
    if not phone:
        return None

    phone = re.split(r"[,，]", phone)[0]
    phone = re.sub(r"[^\d+]", "", phone)

    if phone.startswith("+886"):
        phone = "0" + phone[4:]

    if re.match(r"^0\d{8,9}$", phone) or re.match(r"^09\d{8}$", phone):
        return phone
    return None


def _get_today_day_of_week() -> str:
    """取得今天的星期幾，回傳今天是平日還是週六日(weekday, saturday, sunday)。"""
    weekday = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).weekday()
    if weekday == 5:
        return "saturday"
    elif weekday == 6:
        return "sunday"
    return "weekday"


def _create_restaurant_carousel_column(
    building: str | None, restaurant_info: dict, schedule: str | None = None
) -> CarouselColumn:
    """
    建立餐廳的 CarouselColumn。

    Args:
        building(str): 建築物名稱。
        restaurant_info (dict): 包含餐廳資訊的字典，應包含以下欄位：
            - "area"(str): 餐廳所在建築物名稱。
            - "image"(str): 餐廳圖片網址。
            - "name"(str): 餐廳名稱。
            - "note"(str): 餐廳備註。
            - "phone"(str): 餐廳電話號碼。
            - "schedule"(dict): 餐廳營業時間，應為 dict，key 為星期幾，value 為營業時間。
    """
    actions = []
    tel = _normalize_phone_number(restaurant_info.get("phone"))
    if tel:
        actions.append(URIAction(label=ui("電話聯絡", "Call"), uri=f"tel:{tel}"))
    else:
        actions.append(
            URIAction(label=ui("餐廳資訊", "Restaurant info"), uri="https://ddfm.site.nthu.edu.tw/")
        )
    if not building or building == "其他餐廳":
        building_url = restaurant_info["area"]
    else:
        building_url = building
    location_uri = "https://www.google.com/maps/search/?" + urlencode(
        {"api": 1, "query": f"國立清華大學{building_url}"}, quote_via=quote
    )
    actions.append(
        URIAction(
            label=ui(f"📍 前往{building_url}"[:20], "Directions"),
            uri=location_uri,
        )
    )

    hours = restaurant_info["schedule"].get(schedule or _get_today_day_of_week())
    note = restaurant_info["note"]
    text = "🕛 " + (hours or ui("未提供營業時間", "Hours unavailable"))
    if note:
        text += "\n🗒️ " + (note if len(note) <= 120 else note[:119] + "…")

    area = ui(restaurant_info["area"], restaurant_info.get("area_en") or restaurant_info["area"])
    name = ui(restaurant_info["name"], restaurant_info.get("name_en") or restaurant_info["name"])
    return CarouselColumn(
        title=f"🍴 {area} · {name}",
        text=text,
        thumbnail_image_url=restaurant_info["image"],
        actions=actions,
    )


@command_handler.add_command_with_menu(
    name="隨機餐廳",
    menu_key="dining.random",
    title="隨機餐廳",
    description="不知道吃什麼？讓本汪幫你挑一家！",
    actions=[button_action("dining.random", "來個隨機推薦")],
)
async def handle_random_restaurant(event):
    """處理隨機餐廳指令。"""
    restaurant_data = await nthuapi.get(DINING_API_ENDPOINT)
    if not restaurant_data:
        return unavailable()

    restaurant_data = [building for building in restaurant_data if building.get("restaurants")]
    if not restaurant_data:
        return unavailable()
    random_building = random.choice(restaurant_data)
    random_restaurant = random.choice(random_building["restaurants"])

    restaurant_column = _create_restaurant_carousel_column(
        random_building["building"], random_restaurant
    )

    restaurant_card = carousel_message(
        alt_text=ui(f"隨機推薦：{random_restaurant['name']}", f"Try {random_restaurant['name']}"),
        columns=[restaurant_column],
        quick_reply=QuickReply(
            items=[
                QuickReplyItem(
                    action=button_action(
                        "dining.random",
                        ui("🎲 再來一家", "Another suggestion"),
                        display_text=ui("再幫我挑一家！", "Pick another one!"),
                    )
                ),
                QuickReplyItem(
                    action=button_action("dining.open", ui("🏠 回到主選單", "Back to menu"))
                ),
            ]
        ),
    )
    name = ui(
        random_restaurant["name"], random_restaurant.get("name_en") or random_restaurant["name"]
    )
    return result_reply([restaurant_card], message("result.random", name=name))


@command_handler.add_command_with_menu(
    name="建築餐廳目錄",
    menu_key="dining.directory",
    title="依建築找餐廳",
    description="依建築物瀏覽餐廳列表。",
    actions=[button_action("dining.directory", "查看餐廳目錄")],
)
async def handle_building_directory(event):
    """處理建築餐廳目錄指令。"""
    restaurant_data = await nthuapi.get(DINING_API_ENDPOINT)
    if not restaurant_data:
        return unavailable()

    try:
        page = max(1, int(event.params.get("page", 1)))
    except ValueError:
        return [TextMessage(text=ui("頁碼必須是整數", "Enter a valid page number."))]
    per_page = 10
    start = (page - 1) * per_page
    quick_replies = []
    for building_info in restaurant_data[start : start + per_page]:
        name = building_info["building"]
        label = ui(name, building_info.get("building_en") or name)
        quick_replies.append(
            QuickReplyItem(
                action=button_action(
                    "dining.building",
                    f"🏢 {label}"[:20],
                    display_text=ui(f"{label}有什麼好吃的？", f"What can I eat at {label}?"),
                    building_name=name,
                )
            )
        )
    for target, label in ((page - 1, "nav.previous_page"), (page + 1, "nav.next_page")):
        if 1 <= target <= 9999 and (target - 1) * per_page < len(restaurant_data):
            quick_replies.append(
                QuickReplyItem(
                    action=button_action("dining.directory", message(label), page=target)
                )
            )
    quick_replies.append(dining_back())
    if start >= len(restaurant_data):
        return [
            TextMessage(
                text=ui(
                    "這一頁沒有餐廳，請回到選單重新查詢",
                    "No restaurants on this page. Reopen the dining menu.",
                ),
                quick_reply=QuickReply(items=quick_replies),
            )
        ]

    building_directory_message = TextMessage(
        text=ui("你在哪棟樓附近？本汪幫你找吃的！", "Which building are you near?"),
        quick_reply=QuickReply(items=quick_replies),
    )
    return [building_directory_message]


@command_handler.add_command("建築餐廳")
async def building_restaurant_command(event):
    """處理建築餐廳指令，顯示特定建築的餐廳列表。"""
    params = event.params
    name = params.get("building_name")
    if not name:
        return [
            TextMessage(
                text=ui("請提供建築物名稱", "Enter a building name."),
                quick_reply=QuickReply(items=[dining_back("dining.directory")]),
            )
        ]
    building_info = await nthuapi.get(DINING_API_ENDPOINT, params={"building_name": name})
    if not building_info:
        return unavailable()
    building_info = building_info[0]  # 回傳的是 list，只取第一個 dict

    columns = []
    building_name = building_info["building"]
    for restaurant in building_info["restaurants"]:
        columns.append(_create_restaurant_carousel_column(building_name, restaurant))

    if not columns:
        return unavailable()
    building_restaurants_carousel = carousel_message(
        alt_text=ui(
            f"{building_name}餐廳列表",
            f"Dining at {building_info.get('building_en') or building_name}",
        ),
        columns=columns[:10],
        quick_reply=QuickReply(items=[dining_back("dining.directory"), dining_back()]),
    )
    building_label = ui(building_name, building_info.get("building_en") or building_name)
    return result_reply(
        [building_restaurants_carousel], message("result.building", building=building_label)
    )


@command_handler.add_command_with_menu(
    name="週末餐廳選單",
    menu_key="dining.days",
    title="週末營業餐廳",
    description="查看週末有營業的餐廳。",
    actions=[button_action("dining.days", "查看週末營業")],
)
def handle_weekend_restaurants_menu(event):
    """處理週末營業餐廳指令。"""
    # 要求使用者選取週六或週日
    quick_replies = [
        QuickReplyItem(
            action=button_action(
                "dining.weekend",
                ui("⭐ 週六", "Saturday"),
                display_text=ui("我想看週六的！", "Saturday, please!"),
                schedule="saturday",
            )
        ),
        QuickReplyItem(
            action=button_action(
                "dining.weekend",
                ui("⭐ 週日", "Sunday"),
                display_text=ui("我想看週日的！", "Sunday, please!"),
                schedule="sunday",
            )
        ),
    ]
    return [
        TextMessage(
            text=ui(
                "週六還是週日？本汪幫你看看哪裡有開！",
                "Saturday or Sunday? I’ll check what’s open.",
            ),
            quick_reply=QuickReply(items=quick_replies),
        )
    ]


@command_handler.add_command("週末餐廳")
async def weekend_restaurants_command(event):
    """處理週末營業餐廳指令，顯示週末有營業的餐廳列表。"""
    params = event.params
    schedule = params.get("schedule", "today")
    if schedule not in {"today", "weekday", "saturday", "sunday"}:
        return [TextMessage(text=ui("未知的營業日，請重新選擇", "Invalid day. Choose again."))]
    building_data = await nthuapi.get(
        DINING_API_ENDPOINT, params={"schedule": schedule}, cache=schedule != "today"
    )
    restaurant_data = [
        restaurant
        for building in building_data or []
        for restaurant in building.get("restaurants") or []
    ]
    if not restaurant_data:
        return unavailable()

    open_restaurants_columns = []
    for restaurant in restaurant_data:
        open_restaurants_columns.append(
            _create_restaurant_carousel_column(
                building=None,
                restaurant_info=restaurant,
                schedule=None if schedule == "today" else schedule,
            )
        )

    messages = []
    for offset in range(0, len(open_restaurants_columns), 10):
        carousel = carousel_message(
            alt_text=ui("營業餐廳", "Open restaurants"),
            columns=open_restaurants_columns[offset : offset + 10],
        )
        messages.append(carousel)
    messages = messages[:MAX_REPLY_MESSAGES]
    messages[-1].quick_reply = QuickReply(items=[dining_back("dining.days"), dining_back()])
    day = {
        "today": ui("今天", "today"),
        "weekday": ui("平日", "on weekdays"),
        "saturday": ui("週六", "on Saturday"),
        "sunday": ui("週日", "on Sunday"),
    }[schedule]
    return result_reply(messages, message("result.dining", day=day))
