from src.app.handlers.command_handler import command_handler
from src.app.handlers.postbacks import button_action


@command_handler.add_command_with_menu(
    name="公車時刻表",
    menu_key="menu.transport",
    title="公車時刻表",
    description="點擊這裡查詢公車時刻表",
    actions=[
        button_action("transport.open", "公車"),
    ],
)
def bus_schedule_menu(event):
    return None


@command_handler.add_command_with_menu(
    name="清華校內工讀",
    menu_key="menu.jobs",
    title="清華校內工讀",
    description="點擊這裡查詢清華校內工讀資訊",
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
    description="點擊這裡查詢校務專區",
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
    description="點擊這裡查詢校園地圖",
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
    description="點擊這裡使用神奇海螺",
    actions=[
        button_action("magic.open", "神奇海螺"),
    ],
)
def magic_conch_menu(event):
    return None
