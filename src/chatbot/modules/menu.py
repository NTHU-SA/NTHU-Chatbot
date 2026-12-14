from chatbot.app.handlers.command_handler import command_handler
from chatbot.app.handlers.postbacks import button_action


@command_handler.add_command_with_menu(
    name="公車時刻表",
    menu_key="menu.transport",
    title="公車時刻表",
    description="選擇方向和站點，查看校巴班次。",
    actions=[
        button_action("transport.open", "校園交通"),
    ],
)
def bus_schedule_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="清華校內工讀",
    menu_key="menu.jobs",
    title="清華校內工讀",
    description="看看校內哪些單位正在徵人。",
    actions=[
        button_action("info.jobs", "清華校內工讀"),
    ],
)
def campus_job_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="校務專區",
    menu_key="menu.affair",
    title="校務專區",
    description="查課程、助學資訊、社團和南大校區服務。",
    actions=[
        button_action("affair.open", "校務專區"),
    ],
)
def academic_affairs_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="校園地圖查詢",
    menu_key="menu.map",
    title="校園地圖查詢",
    description="找出校園地點，開啟地圖查看位置。",
    actions=[
        button_action("map.open", "校園地圖查詢"),
    ],
)
def campus_map_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="神奇海螺",
    menu_key="menu.magic",
    title="神奇海螺",
    description="聽個笑話、看看運勢，或把本汪分享給朋友。",
    actions=[
        button_action("magic.open", "神奇海螺"),
    ],
)
def magic_conch_menu(event):
    return None
