from chatbot.app.handlers.command_handler import command_handler
from chatbot.core.locale import current_locale, ui
from chatbot.templates.messages.nthumods_message import deeplink_reply, external_action

DORMS = (
    ("義齋", "Dorm Yi", "yi"),
    ("明齋", "Dorm Ming", "ming"),
    ("實齋", "Dorm Shyr", "shyr"),
    ("新齋", "Dorm Hsin", "hsin"),
    ("華齋", "Dorm Hua", "hua"),
    ("禮齋", "Dorm Li", "li"),
    ("誠齋", "Dorm Cheng", "cheng"),
    ("雅齋", "Dorm Ya", "ya"),
    ("慧齋", "Dorm Huei", "huei"),
    ("靜齋", "Dorm Jing", "jing"),
    ("碩齋", "Dorm Shuo", "shuo"),
    ("仁齋", "Dorm Jen", "jen"),
    ("清華會館", "NTHU Guest House", "tsinghua_hall"),
)


@command_handler.add_default_menu()
def laundry_menu(event):
    lang = current_locale.get()
    actions = [
        external_action(ui("全部宿舍", "All dorms"), "laundry", lang),
        *[external_action(ui(zh, en), "laundry", lang, dorm=slug) for zh, en, slug in DORMS],
    ]
    groups = [
        (ui("洗衣機 · 宿舍 1/2", "Laundry · Dorms 1/2"), actions[:7]),
        (ui("洗衣機 · 宿舍 2/2", "Laundry · Dorms 2/2"), actions[7:]),
    ]
    return deeplink_reply(
        ui("洗衣機即時狀態", "Laundry availability"),
        ui(
            "選擇宿舍，查看洗衣機與烘衣機的即時狀態。",
            "Choose a dorm to check live washer and dryer availability.",
        ),
        groups,
        subtitle=ui("由 NTHU Mods 提供即時資料", "Live data provided by NTHU Mods"),
    )
