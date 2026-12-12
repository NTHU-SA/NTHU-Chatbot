"""Versioned LINE action contract and shared builders."""

import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, quote_plus, urlencode

from linebot.v3.messaging import PostbackAction

from src.application.models.transport import CAMPUS_STOPS, CITY_STOPS
from src.core.locale import current_locale

COMMANDS = {
    "transport.open": "@公車",
    "transport.shuttle": "@公車/接駁車",
    "transport.city": "@公車/交通市公車",
    "transport.coach": "@公車/交通客運",
    "transport.bike": "@公車/交通YouBike",
    "shuttle.stops": "@公車/選擇站點",
    "shuttle.arrivals": "@公車/查詢站點與方向",
    "shuttle.timetable": "@公車/交通班表",
    "shuttle.notices": "@公車/最新公車資訊公告",
    "shuttle.main_map": "@公車/校本部公車",
    "shuttle.nanda_map": "@公車/南大專車",
    "info.open": "@公佈欄",
    "affair.open": "@校務專區",
    "map.open": "@地圖",
    "magic.open": "@神奇海螺",
    "library.open": "@圖書館",
    "dining.open": "@學生餐廳",
    "menu.open": "@選單",
    "onboarding.open": "@新手",
    "onboarding.task": "@新手/任務",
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
ENGLISH_COMMANDS = {
    "@" + action.replace(".", "/").removesuffix("/open"): command
    for action, command in COMMANDS.items()
} | {"@shuttle/direction": "@公車/動態公車查詢"}

LANGUAGES = {"en", "zh"}
SHUTTLE_FILTERS = {
    "route": "all|main|nanda",
    "day": "current|weekday|weekend",
    "time": r"(?:[01]?[0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?",
    "limit": "[1-9][0-9]{0,3}",
}
NAME = r"[^\x00-\x1f\x7f]{1,100}"
SHUTTLE_DIRECTION = "up|down|all"
SHUTTLE_QUERY = SHUTTLE_FILTERS | {
    "direction": SHUTTLE_DIRECTION,
    "stop": "|".join(CAMPUS_STOPS),
    "stop_name": NAME,
}
PAGE = "[1-9][0-9]{0,3}"
CITY_ROUTE = r"[0-9A-Za-zÀ-ž\u3400-\u9fff-]{1,15}"
TASK = "bus|library|dining"
PARAMS = {
    "library.news": {"type": "news|eresources|exhibit|branches", "page": PAGE},
    "map.location": {"query": NAME},
    "dining.building": {"building_name": NAME},
    "dining.directory": {"page": PAGE},
    "dining.weekend": {"schedule": "saturday|sunday|weekday|today"},
    "transport.city": {
        "direction": "all|0|1",
        "route": CITY_ROUTE,
        "stop": "|".join(CITY_STOPS),
        "choose": "1",
        "page": PAGE,
    },
    "transport.coach": {"direction": "0|1"},
    "transport.shuttle": SHUTTLE_FILTERS,
    "shuttle.stops": SHUTTLE_FILTERS | {"direction": SHUTTLE_DIRECTION},
    "shuttle.arrivals": SHUTTLE_QUERY,
    "shuttle.timetable": SHUTTLE_QUERY,
    "onboarding.task": {"n": TASK, "done": rf"(?:{TASK})(?:,(?:{TASK})){{0,2}}"},
}
REQUIRED = {
    "shuttle.stops": {"direction"},
    "shuttle.arrivals": {"direction"},
    "shuttle.timetable": {"direction"},
    "onboarding.task": {"n"},
}
MAX_DATA = 300


@dataclass(frozen=True)
class DecodedPostback:
    action: str
    lang: str
    params: dict[str, str]

    @property
    def command(self):
        return COMMANDS[self.action]


def _validate(action, lang, params):
    if action not in COMMANDS or lang not in LANGUAGES:
        raise ValueError("action or language")
    allowed = PARAMS.get(action, {})
    if (
        any(
            key not in allowed or not value.strip() or not re.fullmatch(allowed[key], value)
            for key, value in params.items()
        )
        or not REQUIRED.get(action, set()) <= params.keys()
    ):
        raise ValueError("invalid parameters")
    if action == "transport.city" and (
        params and "stop" not in params or "page" in params and params.get("choose") != "1"
    ):
        raise ValueError("missing stop or route picker")
    if action in {"shuttle.arrivals", "shuttle.timetable"} and ("stop" in params) == (
        "stop_name" in params
    ):
        raise ValueError("expected one stop identifier")


def _compact_quote(value, safe="", encoding=None, errors=None):
    # LINE limits data by character count. Raw Unicode is also accepted by parse_qsl.
    return "".join(c if not c.isascii() else quote_plus(c, safe) for c in value)


def _check_length(data):
    if len(data.encode("utf-16-le")) // 2 > MAX_DATA:
        raise ValueError("postback data exceeds the LINE limit")


def encode(action, lang, **params):
    params = {key: str(value) for key, value in params.items() if value is not None}
    _validate(action, lang, params)
    fields = {"v": "1", "a": action, **params, "lang": lang}
    data = urlencode(fields)
    if len(data) > MAX_DATA:
        data = urlencode(fields, quote_via=_compact_quote)
    _check_length(data)
    return data


def decode(data):
    _check_length(data)
    if re.search(r"%(?![0-9a-fA-F]{2})", data):
        raise ValueError("invalid URL encoding")
    pairs = parse_qsl(
        data, keep_blank_values=True, strict_parsing=True, errors="strict", max_num_fields=10
    )
    fields = dict(pairs)
    if len(fields) != len(pairs) or fields.pop("v", None) != "1":
        raise ValueError("version or duplicate")
    action = fields.pop("a", "")
    lang = fields.pop("lang", "")
    _validate(action, lang, fields)
    return DecodedPostback(action, lang, fields)


def action_data(action, label, *, lang=None, display_text=None, **params):
    result = {
        "type": "postback",
        "label": label,
        "data": encode(action, lang or current_locale.get(), **params),
    }
    if display_text is not None:
        result["displayText"] = display_text
    return result


def button_action(action, label, **kwargs):
    return PostbackAction.from_dict(action_data(action, label, **kwargs))


def text_language(text: str) -> str | None:
    """Only commands and the help keyword can override the Rich Menu locale."""
    if text.strip().lower() == "help":
        return "en"
    if not text.startswith("@"):
        return None
    head, *parts = text.split()
    values = dict(p.split("=", 1) for p in parts if "=" in p)
    lang = values.get("lang")
    if lang in LANGUAGES:
        return lang
    if head in ENGLISH_COMMANDS or head == "@公車/transport":
        return "en"
    return None


def postback_language(data: str) -> str | None:
    """Recover the language for an invalid button without dispatching its contents."""
    try:
        langs = [
            value
            for key, value in parse_qsl(data, keep_blank_values=True, max_num_fields=10)
            if key == "lang"
        ]
    except ValueError:
        return None
    return langs[0] if len(langs) == 1 and langs[0] in LANGUAGES else None
