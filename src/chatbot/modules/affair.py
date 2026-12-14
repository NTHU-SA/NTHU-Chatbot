from linebot.v3.messaging import URIAction

from chatbot.app.handlers.command_handler import command_handler
from chatbot.core.locale import current_locale, ui
from chatbot.templates.messages.nthumods_message import nthumods_url


def directory_action():
    return URIAction(
        label=ui("校園通訊錄", "Service directory"),
        uri=nthumods_url("directory", current_locale.get()),
        altUri=None,
    )


@command_handler.add_command_with_menu(
    name="課務組各類課程查詢",
    menu_key="affair.courses",
    title="課務組各類課程查詢",
    description="查詢各學期開設的課程。",
    actions=[
        URIAction(
            label="各類課程查詢",
            uri="https://curricul.site.nthu.edu.tw/p/404-1208-102114.php?Lang=zh-tw",
            altUri=None,
        )
    ],
)
def courses_service_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="清華助學系統",
    menu_key="affair.aid",
    title="清華助學系統",
    description="到清華助學系統查看申請資訊。",
    actions=[
        URIAction(
            label="清華助學系統",
            uri="https://meo110.wwlc.nthu.edu.tw/",
            altUri=None,
        )
    ],
)
def scholar_service_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="清華社團列表",
    menu_key="affair.clubs",
    title="清華社團列表",
    description="看看清華有哪些學生社團。",
    actions=[
        URIAction(
            label="查看社團列表",
            uri="https://outrageous-savory-d52.notion.site/d33567eea7814fc6b91744351eb2ba6a",
            altUri=None,
        )
    ],
)
def cluds_service_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="南大校區服務",
    menu_key="affair.nanda",
    title="南大校區服務選單",
    description="查詢南大校區的教室資訊。",
    actions=[
        URIAction(
            label="南大校區服務",
            uri="https://curricul.site.nthu.edu.tw/p/412-1208-16075.php?Lang=zh-tw",
            altUri=None,
        )
    ],
)
def nanda_service_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="NTHU Mods 校務目錄",
    menu_key="affair.directory",
    title="NTHU Mods 校務目錄",
    description="瀏覽校務單位的服務與聯絡資訊。",
    actions=[directory_action],
)
def directory_service_menu(event):
    return None
