"""Inspect the four LINE menus locally, or explicitly apply/roll back a migration."""

import argparse
import json
import os
import re
import struct
import tempfile
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from linebot.v3.messaging import (
    ApiClient,
    ApiException,
    Configuration,
    CreateRichMenuAliasRequest,
    MessagingApi,
    MessagingApiBlob,
    RichMenuRequest,
    UpdateRichMenuAliasRequest,
)

from src.app.handlers.postbacks import action_data, decode
from templates.messages import liff_url

load_dotenv()
LIFF_ID = os.getenv("LIFF_ID", "")
configuration = Configuration(access_token=os.getenv("LINE_CHANNEL_ACCESS_TOKEN"))
ASSETS = Path(__file__).resolve().parents[1] / "data/richmenu"
SIZE = (2500, 1000)
JOURNAL_DIRECTORY = Path(__file__).resolve().parents[1] / ".rich-menu"
PAGES = {
    "main": [
        ("校園交通", "Transport", "transport.open", (0, 200, 810, 800)),
        ("校園公佈欄", "Campus Notices", "info.open", (810, 200, 845, 400)),
        ("校務資訊", "Academic Services", "affair.open", (1655, 200, 845, 400)),
        ("校園地圖", "Campus Map", "map.open", (810, 600, 845, 400)),
        ("神奇海螺", "Magic Conch", "magic.open", (1655, 600, 845, 400)),
    ],
    "more": [
        ("圖書館", "Library", "library.open", (0, 200, 1250, 400)),
        ("學生餐廳", "Dining", "dining.open", (1250, 200, 1250, 400)),
        ("和本汪聊天", "Open Web Chat", "liff", (0, 600, 2500, 400)),
    ],
}


def alias(page, lang):
    return f"menu-{page}" + ("-en" if lang == "en" else "")


def menu(page, lang):
    areas = []

    def area(bounds, action):
        areas.append(
            {
                "bounds": dict(zip(("x", "y", "width", "height"), bounds, strict=True)),
                "action": action,
            }
        )

    tabs = [
        ("常用", "Favorites", alias("main", lang)),
        ("更多", "More", alias("more", lang)),
        ("English", "繁體中文", alias(page, "zh" if lang == "en" else "en")),
    ]
    for (zh, en, target), (x, width) in zip(tabs, [(0, 900), (900, 900), (1800, 700)], strict=True):
        area(
            (x, 0, width, 200),
            {
                "type": "richmenuswitch",
                "label": en if lang == "en" else zh,
                "richMenuAliasId": target,
                "data": f"{target}&from={lang}",
            },
        )
    for zh, en, key, bounds in PAGES[page]:
        label = en if lang == "en" else zh
        action = (
            {"type": "uri", "uri": liff_url(LIFF_ID, lang=lang)}
            if key == "liff"
            else action_data(key, label, lang=lang)
        )
        area(bounds, action | {"label": label})
    name = alias(page, lang)
    return {
        "richmenu_alias": name,
        "richmenu_image": ASSETS / f"{name}.png",
        "richmenu_content": RichMenuRequest.from_dict(
            {
                "size": {"width": SIZE[0], "height": SIZE[1]},
                "selected": False,
                "name": name,
                "chatBarText": "Campus menu" if lang == "en" else "呼叫情報員！",
                "areas": areas,
            }
        ),
    }


rich_menu_list = [menu(page, lang) for lang in ("zh", "en") for page in PAGES]


def validate():
    if not LIFF_ID.strip():
        raise ValueError("LIFF_ID is required for the Rich Menu plan")
    aliases = {alias(page, lang) for page in PAGES for lang in ("en", "zh")}
    for item in rich_menu_list:
        image = item["richmenu_image"].read_bytes()
        lang = "en" if item["richmenu_alias"].endswith("-en") else "zh"
        if (
            image[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
            or struct.unpack(">II", image[16:24]) != SIZE
            or not image.endswith(bytes.fromhex("0000000049454e44ae426082"))
            or len(image) > 1024 * 1024
        ):
            raise ValueError("Invalid rich menu PNG")
        rects = []
        for area in item["richmenu_content"].areas:
            b = area.bounds
            rect = b.x, b.y, b.x + b.width, b.y + b.height
            if not (0 <= rect[0] < rect[2] <= SIZE[0] and 0 <= rect[1] < rect[3] <= SIZE[1]):
                raise ValueError("Invalid bounds")
            if any(
                max(x, rect[0]) < min(r, rect[2]) and max(y, rect[1]) < min(t, rect[3])
                for x, y, r, t in rects
            ):
                raise ValueError("Overlapping areas")
            rects.append(rect)
            a = area.action
            if a.type == "postback":
                if decode(a.data).lang != lang:
                    raise ValueError("Invalid postback locale")
            elif a.type == "richmenuswitch":
                if (
                    a.rich_menu_alias_id not in aliases
                    or a.data != f"{a.rich_menu_alias_id}&from={lang}"
                ):
                    raise ValueError("Invalid switch")
            elif a.type != "uri" or a.uri != liff_url(LIFF_ID, lang=lang):
                raise ValueError("Invalid action")
    if {m["richmenu_alias"] for m in rich_menu_list} != aliases or len(rich_menu_list) != 4:
        raise ValueError("Missing menu")


def snapshot(api):
    aliases = {a.rich_menu_alias_id: a.rich_menu_id for a in api.get_rich_menu_alias_list().aliases}
    try:
        default = api.get_default_rich_menu_id().rich_menu_id
    except ApiException as error:
        if error.status != 404:
            raise
        default = None
    return {
        "aliases": {m["richmenu_alias"]: aliases.get(m["richmenu_alias"]) for m in rich_menu_list},
        "default": default,
    }


def point(api, name, current, target):
    if current == target:
        return
    if not target:
        api.delete_rich_menu_alias(name)
    elif current:
        api.update_rich_menu_alias(name, UpdateRichMenuAliasRequest(richMenuId=target))
    else:
        api.create_rich_menu_alias(
            CreateRichMenuAliasRequest(richMenuAliasId=name, richMenuId=target)
        )


def save_journal(journal, record):
    """Keep the preceding valid record if writing a new checkpoint fails."""
    journal = journal_path(journal)
    with tempfile.NamedTemporaryFile(mode="w", dir=journal.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(record, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
            os.replace(temporary, journal)
        finally:
            temporary.unlink(missing_ok=True)


def journal_path(journal):
    path = Path(journal)
    if path.parent not in (Path("."), JOURNAL_DIRECTORY) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]*\.json", path.name
    ):
        raise ValueError("Journal must be a .json filename without a directory")
    JOURNAL_DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
    if JOURNAL_DIRECTORY.is_symlink():
        raise ValueError("Journal directory must not be a symbolic link")
    return JOURNAL_DIRECTORY / path.name


def restore(api, journal, current):
    record = json.loads(journal.read_text())
    before, new = record["before"], record["new"]
    migration = record.get("migration")
    missing = before["aliases"].keys() - new.keys()
    if migration and missing:
        # A create may succeed server-side before its response reaches the script.
        names = {f"{key}:{migration}": key for key in missing}
        for menu in api.get_rich_menu_list().richmenus:
            if menu.name in names:
                new[names[menu.name]] = menu.rich_menu_id
        save_journal(journal, record)
    if any(
        value not in (before["aliases"][k], new.get(k) or before["aliases"][k])
        for k, value in current["aliases"].items()
    ) or current["default"] not in (before["default"], new.get("menu-main") or before["default"]):
        raise ValueError("Channel state differs from migration journal")
    for key, previous in before["aliases"].items():
        point(api, key, current["aliases"][key], previous)
    if current["default"] != before["default"]:
        if before["default"]:
            api.set_default_rich_menu(before["default"])
        else:
            api.cancel_default_rich_menu()


def set_rich_menu(journal=None, *, rollback=False):
    if not rollback:
        validate()
    if not configuration.access_token or not journal:
        raise ValueError("A journal path and LINE_CHANNEL_ACCESS_TOKEN are required")
    journal = journal_path(journal)
    with ApiClient(configuration) as client:
        api = MessagingApi(client)
        current = snapshot(api)
        if rollback:
            restore(api, journal, current)
            return

        record = {"before": current, "new": {}, "uploaded": [], "migration": uuid4().hex}
        # Reserve the path and persist previous state before creating anything on LINE.
        with open(journal, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as file:
            json.dump(record, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        blob = MessagingApiBlob(client)
        for item in rich_menu_list:
            key = item["richmenu_alias"]
            request = item["richmenu_content"].copy(update={"name": f"{key}:{record['migration']}"})
            menu_id = api.create_rich_menu(request).rich_menu_id
            record["new"][key] = menu_id
            save_journal(journal, record)
            blob.set_rich_menu_image(
                menu_id,
                body=item["richmenu_image"].read_bytes(),
                _headers={"Content-Type": "image/png"},
            )
            record["uploaded"].append(key)
            save_journal(journal, record)
        for key, menu_id in record["new"].items():
            point(api, key, current["aliases"][key], menu_id)
        api.set_default_rich_menu(record["new"]["menu-main"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--apply", type=Path, metavar="NEW_JOURNAL")
    group.add_argument("--rollback", type=Path, metavar="JOURNAL")
    args = parser.parse_args()
    if args.apply or args.rollback:
        set_rich_menu(args.apply or args.rollback, rollback=bool(args.rollback))
    else:
        validate()
        print(
            json.dumps(
                {
                    "menus": [m["richmenu_content"].to_dict() for m in rich_menu_list],
                    "default_alias": "menu-main",
                    "order": [
                        "save previous aliases and default",
                        "create and upload all four with journal checkpoints",
                        "update aliases",
                        "set default",
                    ],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
