"""公車訊息 builder。

對話流程：選單 →（選方向 → 選站點）→ 到站結果。
到站結果依路線分組，一條線一張卡；沒有車時改回說明泡泡。
"""

import re
from datetime import datetime, timedelta, timezone

from .flex_theme import FLEX_THEME, bubble, text

TZ = timezone(timedelta(hours=8))
NTHUMODS_URL = "https://nthumods.com/zh/bus"

BUS_TYPE_NAMES = {
    "route_83": "83 路公車",
    "large-sized_bus": "大型車",
    "middle-sized_bus": "中型車",
}
ROUTE_COLORS = {
    "main_red": "red",
    "main_green": "green",
    "nanda_route_1": "blue",
    "nanda_route_2": "blue",
}
NANDA_ROUTE_NAMES = {"nanda_route_1": "路線一", "nanda_route_2": "路線二"}

# 卡片標題用短名；FLEX_THEME 的 label 留給方向泡泡那種有空間的地方
CARD_ROUTE_LABEL = {"red": "紅線", "green": "綠線", "blue": "藍線 · 南大"}
ROUTE_ORDER = ("red", "green", "blue")
# API 沒給 line 時不依車種猜測，另開一張中性卡，不讓班次憑空消失
UNKNOWN_ROUTE = "unknown"
UNKNOWN_LABEL = "路線待確認"

# 停靠站那行要塞進一張卡，全名會擠爆
SHORT_STOP = {
    "人社院&生科館": "人社院",
    "台積館": "台積",
    "奕園停車場": "奕園",
    "教育學院大樓&南門停車場": "教院南門",
    "南大校區校門口右側(食品路校牆邊)": "南大",
}

# description 混了三種東西：車型、停駛/加開、收費。分開處理，不要整串塞進灰字。
_BUS_TYPE_NOISE = re.compile(r"^[大中小]型巴士$")  # 與 bus_type 重複
_SUSPEND_ON = re.compile(r"週([一二三四五六日天])停駛")
_FARE_HINT = ("付費", "收費")
WEEKDAY_CHAR = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}

NO_BUS_COPY = {
    "after_last": ("末班車已過", None),
    "before_first": ("尚未發車", "今日首班"),
    # 今天整天沒車：時刻表上今天就沒有班次。
    "no_service": ("今日無班次", None),
    # 時刻表上還有車，但今天剩下的全部停駛。早一點可能有車開過，
    # 所以不能說「今日無班次」，也不能說「末班車已過」。
    "suspended": ("今日剩餘班次停駛", None),
    # 查指定營運日（平日／假日）而那天的時刻表是空的。是事實不是故障，但與「今天」
    # 無關；上方文字訊息已寫出是哪個營運日。
    "no_runs": ("沒有班次", None),
    # 不知道首末班時不要猜。這是「查不到」不是「沒有」：只有班表 API 失敗才會
    # 走到，字面要讓人知道該再試，不是當成事實。
    "unknown": ("暫時查不到班次", None),
}


def _color(name: str) -> str:
    return FLEX_THEME["colors"][name]


def _separator() -> dict:
    return {"type": "separator", "margin": "md", "color": _color("line")}


def short_stop(stop: str) -> str:
    return SHORT_STOP.get(stop, stop)


def runs_today(description: str | None, weekday: int | None = None) -> bool:
    """備註說今天停駛就回 False。只比對今天：「週六停駛」在星期二照常顯示。"""
    note = (description or "").strip()
    if "停駛" not in note:
        return True
    today = datetime.now(TZ).weekday() if weekday is None else weekday
    named = _SUSPEND_ON.findall(note)
    if named:
        return all(WEEKDAY_CHAR[char] != today for char in named)
    return False  # 沒指定星期的「停駛」一律當作不開


def split_note(description: str | None) -> tuple[str | None, str | None]:
    """把備註拆成（收費提醒, 其他備註）；與 bus_type 重複的車型字眼丟掉。"""
    note = (description or "").strip()
    if not note:
        return None, None
    parts = [part.strip() for part in re.split(r"[,，、]", note) if part.strip()]
    parts = [part for part in parts if not _BUS_TYPE_NOISE.match(part)]
    fare = [part for part in parts if any(hint in part for hint in _FARE_HINT)]
    other = [part for part in parts if part not in fare]
    return ("、".join(fare) or None), ("、".join(other) or None)


def service_state(
    first_time: str | None, last_time: str | None, now: datetime | None = None
) -> str:
    """比對現在時刻與今日首末班，決定是哪一種「沒有車」。

    還沒到末班卻沒有車可顯示，代表即時查詢和整天班表對不上；那時說「末班車已過」
    是在陳述一件沒發生的事，改說查不到。
    """
    if not first_time or not last_time:
        return "no_service"
    current = (now or datetime.now(TZ)).strftime("%H:%M")
    if current < first_time:
        return "before_first"
    if current < last_time:
        return "unknown"
    return "after_last"


def _minutes_until(arrive_time: str, now: datetime) -> int | None:
    try:
        hour, minute = (int(part) for part in arrive_time.split(":"))
    except ValueError, AttributeError:
        return None
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target < now - timedelta(minutes=1):
        target += timedelta(days=1)
    return round((target - now).total_seconds() / 60)


def countdown_text(minutes: int | None) -> str:
    """等候時間要讓人一眼讀懂。週末班距以小時計，「還有 363 分鐘」沒人會換算。"""
    if minutes is None:
        return "時間未知"
    if minutes <= 0:
        return "即將進站"
    if minutes < 60:
        return f"還有 {minutes} 分鐘"
    hours, rest = divmod(minutes, 60)
    return f"還有 {hours} 小時" if not rest else f"還有 {hours} 小時 {rest} 分"


def _action_footer(action: dict, ink: str) -> dict:
    """說明泡泡自己的出口；到站卡的動作全部放在 Quick Reply。"""
    return {
        "type": "box",
        "layout": "vertical",
        "paddingAll": FLEX_THEME["spacing"]["footer"],
        "backgroundColor": _color("surface"),
        "contents": [
            {
                "type": "button",
                "style": "link",
                "height": FLEX_THEME["components"]["button_height"],
                "color": ink,
                "action": action,
            }
        ],
    }


def fare_badge(note: str) -> dict:
    """要花錢的車給橘色標籤，不能跟一般備註長得一樣。"""
    return {
        "type": "box",
        "layout": "vertical",
        "backgroundColor": _color("warning_tint"),
        "cornerRadius": FLEX_THEME["radii"]["badge"],
        "paddingAll": FLEX_THEME["spacing"]["row"],
        "margin": "md",
        "contents": [
            {
                "type": "text",
                "text": "💰 " + note,
                "size": FLEX_THEME["typography"]["caption"],
                "color": _color("warning"),
                "weight": "bold",
                "wrap": True,
            }
        ],
    }


def route_badge(line: str | None, status: str = "路線待確認", *, compact: bool = False) -> dict:
    """一條線一個色塊。整行三個顏色擠在一起時反而分不出來。"""
    key = ROUTE_COLORS.get(line, line)
    route = FLEX_THEME["routes"].get(key or "")
    label = route["label"] if route else status
    if compact and key == "blue":
        label = label.split(" · ", 1)[0]
    if not compact and line in NANDA_ROUTE_NAMES:
        label += " · " + NANDA_ROUTE_NAMES[line]
    badge = {
        "type": "box",
        "layout": "vertical",
        "backgroundColor": route["tint"] if route else _color("background"),
        "cornerRadius": FLEX_THEME["radii"]["badge"],
        "paddingAll": FLEX_THEME["spacing"]["row"],
        "contents": [
            {
                **text(label, size="badge" if compact else "caption", weight="bold"),
                "color": route["ink"] if route else _color("muted"),
            }
        ],
    }
    if compact:
        badge.pop("paddingAll")
        badge.update(
            flex=0,
            paddingTop=FLEX_THEME["spacing"]["badge_y"],
            paddingBottom=FLEX_THEME["spacing"]["badge_y"],
            paddingStart=FLEX_THEME["spacing"]["badge_x"],
            paddingEnd=FLEX_THEME["spacing"]["badge_x"],
        )
    return badge


def stops_line(stops: list[str], stop_name: str) -> dict:
    """停靠站序列，使用者所在的站標深色。"""
    spans = [{"type": "span", "text": "經過 ", "color": _color("muted")}]
    for index, stop in enumerate(stops):
        if index:
            spans.append({"type": "span", "text": " › ", "color": _color("line")})
        here = stop == stop_name
        spans.append(
            {
                "type": "span",
                "text": short_stop(stop),
                "color": _color("text") if here else _color("muted"),
                "weight": "bold" if here else "regular",
            }
        )
    return {
        "type": "text",
        "text": "經過 " + " › ".join(short_stop(stop) for stop in stops),
        "contents": spans,
        "size": FLEX_THEME["typography"]["caption"],
        "wrap": True,
    }


def _route_card(
    route_key: str,
    arrivals: list[dict],
    stop_name: str,
    direction_name: str,
    updated_at: str,
    now: datetime,
) -> dict:
    route = FLEX_THEME["routes"].get(route_key) or {
        "ink": _color("muted"),
        "tint": _color("background"),
    }
    label = CARD_ROUTE_LABEL.get(route_key, UNKNOWN_LABEL)
    first, rest = arrivals[0], arrivals[1:]
    countdown = countdown_text(_minutes_until(first["arrive_time"], now))

    fare, note = split_note(first.get("description"))
    body = [
        {
            **text(f"預計 {first['arrive_time']} 到站", size="arrival", weight="bold"),
            "color": route["ink"],
        },
        text(
            f"{countdown} · {BUS_TYPE_NAMES.get(first.get('bus_type'), '校園公車')}", size="value"
        ),
    ]
    if fare:
        body.append(fare_badge(fare))
    body += [
        _separator(),
        text(f"{short_stop(first['dep_stop'])} {first['dep_time']} 發車"),
    ]
    if rest:
        body.append(
            text("後續到站 " + " · ".join(item["arrive_time"] for item in rest[:3]), color="muted")
        )
    if note:
        body.append(text(note, size="caption", color="muted"))
    if first.get("stops"):
        body += [_separator(), stops_line(first["stops"], stop_name)]

    return {
        "type": "bubble",
        "size": FLEX_THEME["components"]["bubble_size"],
        "header": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["header"],
            "backgroundColor": route["tint"],
            "spacing": "xs",
            "contents": [
                {
                    **text(label, size="title", weight="bold"),
                    "color": route["ink"],
                },
                {
                    **text(f"{stop_name} · {direction_name} · {updated_at} 更新", size="caption"),
                    "color": route["ink"],
                },
            ],
        },
        "body": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["body"],
            "spacing": FLEX_THEME["spacing"]["item_gap"],
            "backgroundColor": _color("surface"),
            "contents": body,
        },
        "styles": {
            "body": {"backgroundColor": _color("background")},
            "footer": {"backgroundColor": _color("surface")},
        },
    }


def bus_arrival_carousel(
    arrivals: list[dict],
    stop_name: str,
    direction_name: str,
    now: datetime | None = None,
) -> dict:
    """依路線分組，紅綠藍各一張。該站沒有的線不出現，所以張數是 1~3 不是固定 3。"""
    moment = now or datetime.now(TZ)
    grouped: dict[str, list[dict]] = {}
    for arrival in arrivals:
        key = ROUTE_COLORS.get(arrival.get("line"), UNKNOWN_ROUTE)
        grouped.setdefault(key, []).append(arrival)
    for items in grouped.values():
        items.sort(key=lambda item: item["arrive_time"])

    updated_at = moment.strftime("%H:%M")
    cards = [
        _route_card(key, grouped[key], stop_name, direction_name, updated_at, moment)
        for key in (*ROUTE_ORDER, UNKNOWN_ROUTE)
        if grouped.get(key)
    ]
    if not cards:
        raise ValueError("No arrivals to render")
    return {"type": "carousel", "contents": cards}


def no_bus_bubble(
    stop_name: str,
    direction_name: str,
    *,
    state: str,
    today_time: str | None = None,
    next_time: str | None = None,
    next_label: str = "明日首班",
    direction: str = "up",
) -> dict:
    """沒有車的三種情況共用一張泡泡。寫死「末班車已過」在清晨會變成假資訊。"""
    headline, time_label = NO_BUS_COPY[state]
    rows = [{**text(headline, size="title", weight="bold"), "color": _color("text")}]
    if time_label and today_time:
        rows.append(text(f"{time_label} {today_time}", color="muted"))
    if next_time:
        rows += [_separator(), text(f"{next_label} {next_time}")]

    return {
        "type": "bubble",
        "size": FLEX_THEME["components"]["notice_size"],
        "header": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["header"],
            "backgroundColor": _color("tint"),
            "contents": [text(f"{stop_name} · {direction_name}", size="caption", color="muted")],
        },
        "body": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["body"],
            "spacing": FLEX_THEME["spacing"]["item_gap"],
            "backgroundColor": _color("surface"),
            "contents": rows,
        },
        "footer": _action_footer(
            {
                "type": "postback",
                "label": "換一個站看看",
                "data": f"@公車/選擇站點 direction={direction}",
                "displayText": "重新選擇站點",
            },
            _color("brand"),
        ),
        "styles": {
            "body": {"backgroundColor": _color("background")},
            "footer": {"backgroundColor": _color("surface")},
        },
    }


def _first_per_route(arrivals: list[dict], limit: int) -> list[dict]:
    """每條線保留最早的 `limit` 班，順序不變。"""
    kept, counts = [], {}
    for item in arrivals:
        key = ROUTE_COLORS.get(item.get("line"), UNKNOWN_ROUTE)
        if counts.get(key, 0) < limit:
            counts[key] = counts.get(key, 0) + 1
            kept.append(item)
    return kept


def bus_reply(
    arrivals: list[dict],
    stop_name: str,
    direction_name: str,
    *,
    direction: str = "up",
    first_time: str | None,
    last_time: str | None,
    tomorrow_first: str | None = None,
    limit: int | None = None,
    today_only: bool = True,
    hours_known: bool = True,
    now: datetime | None = None,
) -> dict:
    """回傳到站輪播，或在尚未發車／沒有車時回傳說明泡泡。

    先濾掉今天停駛的班次再截斷到 `limit`：反過來的話，前幾班剛好都停駛就會
    誤判成沒有車，其實後面還有。`limit` 是每條線各自的班數：一條線一張卡，
    全部合計截斷的話，班次密的線會把其他線整張擠掉。

    `today_only=False` 用於查詢指定營運日（平日／假日）而不是今天 —— 那時
    「現在幾點」和「今天星期幾」都不是判斷依據，所以停駛過濾與首末班判斷
    都跳過，直接把時刻表呈現出來。

    `hours_known=False` 表示連今日首末班都查不到（例如班表 API 失敗）。那時
    不能說「今日無班次」—— 那是在把查詢失敗講成沒有車。

    清晨不顯示「還有 421 分鐘」的到站卡：比對現在是否早於今日首班就夠，
    不需要分鐘數門檻。有真實班次時相信班次，沒有才用推算的狀態。
    """
    moment = now or datetime.now(TZ)

    if today_only:
        runnable = [
            item for item in arrivals if runs_today(item.get("description"), moment.weekday())
        ]
    else:
        runnable = list(arrivals)
    if limit is not None:
        runnable = _first_per_route(runnable, limit)

    if not today_only or not hours_known:
        # 查別的營運日、或連今日首末班都查不到時，不能宣稱「今天」怎麼樣。
        # 指定營運日的班表查到了是空的，就是那天沒車；今日首末班查不到才是不知道。
        if not runnable:
            state = "no_runs" if not today_only else "unknown"
            return no_bus_bubble(stop_name, direction_name, state=state, direction=direction)
        return bus_arrival_carousel(runnable, stop_name, direction_name, moment)

    state = service_state(first_time, last_time, moment)
    if state == "before_first":
        return no_bus_bubble(
            stop_name, direction_name, state=state, today_time=first_time, direction=direction
        )
    if arrivals and not runnable:
        # 時刻表上還有班次，但今天全部停駛：末班其實沒到，說「已過」不對
        state = "suspended"
    if not runnable:
        return no_bus_bubble(
            stop_name,
            direction_name,
            state=state,
            # 查不到時連「明日首班」也不提：不知道今天的狀況，就別推薦明天
            next_time=None if state == "unknown" else tomorrow_first,
            direction=direction,
        )
    return bus_arrival_carousel(runnable, stop_name, direction_name, moment)


def _menu_button(action: dict, *, primary: bool = False, external: bool = False) -> dict:
    if external:
        color = FLEX_THEME["routes"]["blue"]["tint"]
    else:
        color = _color("brand") if primary else _color("surface")
    return {
        "type": "button",
        "style": "primary" if primary else "secondary",
        "color": color,
        "height": FLEX_THEME["components"]["button_height"],
        "action": action,
    }


def bus_menu_bubble(*, expanded: bool = False) -> dict:
    options = [
        ("動態查詢", "@公車/動態公車查詢"),
        ("最新資訊", "@公車/最新公車資訊公告"),
        ("校本部路線圖", "@公車/校本部公車"),
        ("南大專車", "@公車/南大專車"),
    ]
    if expanded:
        options.insert(0, ("交通資訊 · Transport", "@公車/交通"))
    contents = [
        _menu_button(
            {"type": "postback", "label": label, "data": data, "displayText": label},
            primary=index == 0,
        )
        for index, (label, data) in enumerate(options)
    ]
    contents.append(_separator())
    contents.append(
        _menu_button(
            {"type": "uri", "label": "NTHUMods 公車查詢 ↗", "uri": NTHUMODS_URL}, external=True
        )
    )
    return {
        "type": "bubble",
        "size": FLEX_THEME["components"]["bubble_size"],
        "header": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["header"],
            "backgroundColor": _color("tint"),
            "spacing": "xs",
            "contents": [
                text("🚌 公車", size="title", weight="bold"),
                text("想查什麼？", size="caption", color="muted"),
            ],
        },
        "body": {
            "type": "box",
            "layout": "vertical",
            "paddingAll": FLEX_THEME["spacing"]["body"],
            "spacing": FLEX_THEME["spacing"]["item_gap"],
            "backgroundColor": _color("background"),
            "contents": contents,
        },
        "styles": {
            "body": {"backgroundColor": _color("background")},
            "footer": {"backgroundColor": _color("surface")},
        },
    }


def direction_prompt() -> str:
    labels = " · ".join(FLEX_THEME["routes"][key]["label"] for key in ROUTE_ORDER)
    return "搭校巴，先選方向\n上山含往南大校區，下山含往校本部\n" + labels


# 校方班表只分平日／假日，沒有行事曆：國定假日會照平日班表顯示
HOLIDAY_NOTE = "國定假日與連假的班次以學校公告為準，可在公車選單的「最新資訊」查看。"


def direction_bubble() -> dict:
    """三條線各一個色塊。方向按鈕在 Quick Reply，不放卡上 —— 同一組動作出現兩次太吵。

    每次查到站都會先經過這張卡，所以國定假日的提醒放在這裡。
    """
    return bubble(
        "搭校巴，先選方向",
        [
            text("上山含往南大校區，下山含往校本部。選好方向後，再選擇搭乘站點。", color="muted"),
            {
                "type": "box",
                "layout": "vertical",
                "spacing": FLEX_THEME["spacing"]["item_gap"],
                "contents": [route_badge(line) for line in ROUTE_ORDER],
            },
            text(HOLIDAY_NOTE, size="caption", color="muted"),
        ],
    )
