import os
import random

from linebot.v3.messaging import (
    ImageMessage,
    LocationMessage,
    QuickReply,
    QuickReplyItem,
    TextMessage,
    URIAction,
)

from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import button_action
from src.core.config import parse_cors_origins
from src.core.locale import current_locale, ui
from src.utils import nthuapi

CAMPUS_MAP_IMAGE_URLS = (
    "https://www.nthu.edu.tw/public/images/NTHU_road1131231.jpg",
    "https://www.nthu.edu.tw/public/images/google_nthu.jpg",
)
CAMPUS_3D_MAP_URL = "https://3dcampusguide.nthu.edu.tw/?openExternalBrowser=1"
CAMPUS_MAP_PREVIEW_PATHS = (
    "images/campus-road-preview.jpg",
    "images/campus-google-preview.jpg",
)
DEFAULT_CAMPUS_MAP_PREVIEW_ORIGIN = "https://chat.nthusa.tw"


def campus_map_preview_origin() -> str:
    origins = parse_cors_origins(os.getenv("CORS_ALLOWED_ORIGINS"))
    return next(
        (origin for origin in origins if origin.startswith("https://")),
        DEFAULT_CAMPUS_MAP_PREVIEW_ORIGIN,
    )


def campus_map_messages() -> list[ImageMessage]:
    origin = campus_map_preview_origin()
    return [
        ImageMessage(
            original_content_url=original_url,
            preview_image_url=f"{origin}/{preview_path}",
        )
        for original_url, preview_path in zip(
            CAMPUS_MAP_IMAGE_URLS, CAMPUS_MAP_PREVIEW_PATHS, strict=True
        )
    ]


def _location_name(location: dict) -> str:
    return ui(location["name"], location.get("name_en") or location["name"])


@command_handler.add_default_menu()
async def list_quick_reply(event):
    messages = campus_map_messages()
    intro = ui(
        "汪！這裡是兩張校園地圖。\n\n"
        "學務處也有開發 3D 校園地圖喔：\n"
        f"{CAMPUS_3D_MAP_URL}\n\n"
        "你也可以輸入你想前往的地點，讓本汪幫你查！",
        "Here are two campus maps.\n\n"
        "The Office of Student Affairs also developed a 3D campus guide:\n"
        f"{CAMPUS_3D_MAP_URL}\n\n"
        "You can also enter where you want to go, and I'll look it up!",
    )
    map_data = await nthuapi.get("/locations")
    if not map_data:
        return messages + [
            TextMessage(
                text=ui(
                    f"{intro}\n\n目前沒有地點資料，請稍後再試",
                    f"{intro}\n\nLocation data is unavailable. Please try again.",
                )
            )
        ]
    quick_replies = []
    for location in map_data:
        if current_locale.get() == "en" and not location.get("name_en"):
            continue
        name = _location_name(location)
        quick_replies.append(
            QuickReplyItem(
                action=button_action(
                    "map.location",
                    name[:20],
                    display_text=ui(f"我想去{name}", f"How do I get to {name}?"),
                    query=name,
                )
            )
        )
    if len(quick_replies) > 10:
        quick_replies = random.sample(quick_replies, 10)
    return messages + [
        TextMessage(
            text=intro,
            quick_reply=QuickReply(items=quick_replies) if quick_replies else None,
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
    exact_matches = [
        location for location in map_data if query in (location["name"], location.get("name_en"))
    ]
    messages = []
    for location in (exact_matches or map_data)[:5]:
        map_url = f"https://maps.google.com/?q={location['latitude']},{location['longitude']}"
        name = _location_name(location)
        messages.append(
            LocationMessage(
                title=name[:100],
                address=name[:100],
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
