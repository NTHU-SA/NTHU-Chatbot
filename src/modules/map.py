import random

from linebot.v3.messaging import (
    LocationMessage,
    QuickReply,
    QuickReplyItem,
    TextMessage,
    URIAction,
)

from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import button_action
from src.core.locale import ui
from src.utils import nthuapi


@command_handler.add_default_menu()
async def list_quick_reply(event):
    map_data = await nthuapi.get("/locations")
    if not map_data:
        return [
            TextMessage(
                text=ui(
                    "目前沒有地點資料，請稍後再試",
                    "Location data is unavailable. Please try again.",
                )
            )
        ]
    quick_replies = []
    for location in map_data:
        name = location["name"]
        label = ui(name, location.get("name_en") or name)
        quick_replies.append(
            QuickReplyItem(action=button_action("map.location", label[:20], query=name))
        )
    if len(quick_replies) > 10:
        quick_replies = random.sample(quick_replies, 10)
    return [
        TextMessage(
            text=ui("請選擇地點", "Choose a location"), quick_reply=QuickReply(items=quick_replies)
        )
    ]


@command_handler.add_command("地點")
async def handle_location_command(event):
    params = event.params
    query = params.get("query", "")
    if not query.strip():
        return [TextMessage(text=ui("請提供要查詢的地點名稱", "Enter a location name."))]
    map_data = await nthuapi.get("/locations", params={"name": query, "fuzzy": True})
    back = QuickReplyItem(action=button_action("map.open", ui("回到地圖", "Back to map")))
    if not map_data:
        return [
            TextMessage(
                text=ui("找不到地點資料", "No matching location found."),
                quick_reply=QuickReply(items=[back]),
            )
        ]
    exact_matches = [location for location in map_data if location["name"] == query]
    messages = []
    for location in (exact_matches or map_data)[:5]:
        map_url = f"https://maps.google.com/?q={location['latitude']},{location['longitude']}"
        name = ui(location["name"], location.get("name_en") or location["name"])
        messages.append(
            LocationMessage(
                title=name[:100],
                address=location["name"][:100],
                latitude=float(location["latitude"]),
                longitude=float(location["longitude"]),
                quickReply=QuickReply(
                    items=[
                        QuickReplyItem(
                            action=URIAction(label=ui("地圖導航", "Directions"), uri=map_url)
                        ),
                        back,
                    ]
                ),
            )
        )
    return messages
