from chatbot.app.handlers.command_handler import command_handler
from chatbot.core.locale import current_locale, ui
from chatbot.templates.messages.nthumods_message import deeplink_reply, external_action

LIVE_VENUES = (
    ("羽球館", "Badminton Hall", "羽球館"),
    ("網球場", "Tennis Courts", "網球場"),
    ("桌球館", "Table Tennis Hall", "桌球館"),
    ("游泳池", "Swimming Pool", "游泳池"),
    ("重訓室", "Weight Room", "體能訓練室(重訓室)"),
)

INDOOR_VENUES = (
    ("體育館", "Sports Center", "體育館"),
    ("體適能教室", "Fitness Classroom", "體適能教室"),
    ("舞蹈教室", "Dance Studio", "舞蹈教室"),
    ("柔道教室", "Judo Room", "柔道教室"),
    ("韻律教室", "Rhythmic Classroom", "韻律教室"),
    ("瑜珈教室", "Yoga Classroom", "瑜珈教室"),
)

OUTDOOR_VENUES = (
    ("棒球場", "Baseball Field", "棒球場"),
    ("操場", "Track", "操場"),
    ("足球場", "Soccer Field", "足球場"),
    ("室外籃球場", "Outdoor Basketball Courts", "室外籃球場"),
    ("室外排球場", "Outdoor Volleyball Courts", "室外排球場"),
    ("羽球場", "Badminton Courts", "羽球場"),
    ("南大校區場館", "Nanda Campus Venues", "南大校區場館"),
)


def venue_action(lang: str, names: tuple[str, str, str]) -> dict:
    zh, en, facility = names
    return external_action(ui(zh, en), "sports-venues", lang, facility=facility)


@command_handler.add_default_menu()
def sports_menu(event):
    lang = current_locale.get()
    subtitle = ui(
        "由 NTHU Mods 提供即時人流與開館資訊",
        "Live occupancy and opening hours provided by NTHU Mods",
    )
    groups = [
        (
            ui("場館人流", "Live facility occupancy"),
            [
                external_action(ui("全部場館", "All venues"), "sports-venues", lang),
                *[venue_action(lang, venue) for venue in LIVE_VENUES],
            ],
        ),
        (
            ui("室內場地", "Indoor venues"),
            [venue_action(lang, venue) for venue in INDOOR_VENUES],
        ),
        (
            ui("戶外與南大校區", "Outdoor and Nanda venues"),
            [venue_action(lang, venue) for venue in OUTDOOR_VENUES],
        ),
    ]
    return deeplink_reply(
        ui("體育場館即時資訊", "Sports venue information"),
        ui(
            "選擇場館，查看目前使用人數、開館狀態與完整頁面。",
            "Choose a venue for live occupancy, opening status, and its full detail page.",
        ),
        groups,
        subtitle=subtitle,
    )
