"""Versioned LINE action contract. Legacy commands still enter the same dispatcher."""

import re
from urllib.parse import parse_qsl, urlencode

COMMANDS = {
    "transport.open": "@公車",
    "transport.shuttle": "@公車/接駁車",
    "transport.city": "@公車/交通市公車",
    "transport.coach": "@公車/交通客運",
    "transport.bike": "@公車/交通YouBike",
    "info.open": "@公佈欄",
    "affair.open": "@校務專區",
    "map.open": "@地圖",
    "magic.open": "@神奇海螺",
    "library.open": "@圖書館",
    "dining.open": "@學生餐廳",
    "library.spaces": "@圖書館/空間狀況",
    "library.news": "@圖書館/rss",
    "info.jobs": "@公佈欄/清華校內工讀",
    "info.arts": "@公佈欄/清華藝文活動",
    "map.location": "@地圖/地點",
    "magic.share": "@神奇海螺/分享給好友",
    "magic.story": "@神奇海螺/笑一下",
    "magic.fortune": "@神奇海螺/今日運勢",
    "dining.random": "@學生餐廳/隨機餐廳",
    "dining.directory": "@學生餐廳/建築餐廳目錄",
    "dining.building": "@學生餐廳/建築餐廳",
    "dining.days": "@學生餐廳/週末餐廳選單",
    "dining.weekend": "@學生餐廳/週末餐廳",
    "help.open": "@說明",
}
ACTION_IDS = {cmd: key for key, cmd in COMMANDS.items()}
ACTION_IDS["@公車/交通"] = "transport.open"
PARAMS = {
    "library.news": {"type": "news|eresources|exhibit|branches", "page": "[1-9][0-9]{0,3}"},
    "map.location": {"query": r"[^\s=]{1,100}"},
    "dining.building": {"building_name": r"[^\s=]{1,100}"},
    "dining.weekend": {"schedule": "saturday|sunday|weekday|today"},
    "transport.city": {
        "direction": "all|0|1",
        "route": r"[0-9A-Za-zÀ-ž\u3400-\u9fff-]{1,15}",
        "stop": "nanda|north|nthu|station",
        "choose": "1",
        "page": "[1-9][0-9]{0,3}",
    },
    "transport.coach": {"direction": "taipei|hsinchu|0|1", "stop": "station|mackay|nthu"},
    "transport.bike": {"stop": "all|north|delta|nanda"},
}


def encode(action, lang, **params):
    return urlencode({"v": "1", "a": action, **params, "lang": lang})


def decode(data):
    pairs = parse_qsl(data, keep_blank_values=True, strict_parsing=True, max_num_fields=10)
    fields = dict(pairs)
    if len(fields) != len(pairs) or fields.pop("v", None) != "1":
        raise ValueError("version or duplicate")
    action = fields.pop("a", "")
    lang = fields.pop("lang", "")
    if action not in COMMANDS or lang not in {"en", "zh"}:
        raise ValueError("action or language")
    allowed = PARAMS.get(action, {})
    if any(k not in allowed or not re.fullmatch(allowed[k], v) for k, v in fields.items()):
        raise ValueError("invalid parameters")
    if action == "transport.city" and (
        fields and "stop" not in fields or "page" in fields and fields.get("choose") != "1"
    ):
        raise ValueError("missing stop or route picker")
    return " ".join([COMMANDS[action], f"lang={lang}", *(f"{k}={v}" for k, v in fields.items())])


def reply_language(data):
    if data.endswith("-en") or data.strip().lower() == "help":
        return "en"
    if data.startswith("@"):
        parts = data.split()
        lang = dict(p.split("=", 1) for p in parts[1:] if "=" in p).get("lang")
        return lang if lang in {"zh", "en"} else ("en" if parts[0] == "@公車/transport" else "zh")
    return "en" if ("lang", "en") in parse_qsl(data) else "zh"


def localize_actions(node, lang):
    """Update only command actions on the serialized reply, leaving source content intact."""
    if isinstance(node, list):
        for child in node:
            localize_actions(child, lang)
    elif isinstance(node, dict):
        for child in node.values():
            localize_actions(child, lang)
        kind = node.get("type")
        command = node.get("data" if kind == "postback" else "text", "")
        if kind not in {"message", "postback"} or not command.startswith("@"):
            return
        head, *pairs = command.split()
        params = dict(pair.split("=", 1) for pair in pairs if "=" in pair)
        locale = params.pop("lang", lang)
        if head in ACTION_IDS and params.keys() <= PARAMS.get(ACTION_IDS[head], {}).keys():
            node["data"] = encode(ACTION_IDS[head], locale, **params)
        elif lang == "en" and " lang=" not in command:
            node["data"] = command + " lang=en"
        elif kind == "postback":
            return
        else:
            node["data"] = command
        node["type"] = "postback"
        node.pop("text", None)
        node.pop("displayText", None)
