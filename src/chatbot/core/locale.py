"""LINE reply language scoped to a single command, including async child calls."""

from contextvars import ContextVar

current_locale = ContextVar("command_locale", default="zh")


def tr(lang: str, zh: str, en: str) -> str:
    return en if lang == "en" else zh


def ui(zh: str, en: str) -> str:
    return tr(current_locale.get(), zh, en)


COPY = {
    "result.queried": ("查詢時間：{time}", "Checked {time} (UTC+8)"),
    "result.updated": ("最後更新時間：{time} · TDX", "Last updated {time} · TDX (UTC+8)"),
    "result.published": ("最新公告日期：{date}", "Latest notice: {date}"),
    "result.jobs": (
        "本汪把校內徵才公告叼回來了 🐾",
        "Here are the campus job openings I found!",
    ),
    "result.arts": (
        "本汪找到這些藝文活動，有想去的嗎？",
        "Here are the campus arts events I found!",
    ),
    "result.notices": ("本汪幫你整理了校巴公告！", "Here are the campus shuttle notices!"),
    "result.shuttle": (
        "本汪幫你查了{day}{direction}的校巴！",
        "Shuttle · {direction} · {day}",
    ),
    "result.city": ("本汪幫你查了{stop}的公車動態！", "Here’s the bus update for {stop}!"),
    "result.coach": (
        "本汪查好豪泰 2011 囉，左右滑看去回程！",
        "Howtai 2011 · Swipe for both directions.",
    ),
    "result.bike": (
        "本汪幫你查了 YouBike 借還狀況！",
        "Here’s where to find YouBike bikes and docks!",
    ),
    "result.spaces": (
        "本汪幫你查了圖書館的剩餘空間！",
        "Here’s the latest library space availability!",
    ),
    "result.news": ("本汪幫你整理了圖書館消息！", "Here’s the library news!"),
    "result.random": ("本汪選了「{name}」！今天試試看？", "How about {name} for your next meal?"),
    "result.building": (
        "本汪幫你找到了{building}的餐廳！",
        "Here are the dining options at {building}!",
    ),
    "result.dining": ("本汪幫你找到了{day}營業的餐廳！", "Here are the restaurants open {day}!"),
    "error.unexpected": (
        "處理訊息時發生錯誤，請稍後再試。",
        "Something went wrong. Please try again.",
    ),
    "error.disabled": (
        "這個功能暫停使用中，請稍後再試。",
        "This feature is temporarily unavailable.",
    ),
    "error.invalid_button": (
        "按鈕資料無效，請重新開啟選單。",
        "Invalid button. Please reopen the menu.",
    ),
    "error.menu_switch": ("選單切換失敗，請再試一次。", "Menu switch failed. Please try again."),
    "nav.back": ("返回", "Back"),
    "nav.refresh": ("更新", "Refresh"),
    "nav.next_page": ("下一頁", "Next page"),
    "nav.previous_page": ("上一頁", "Previous page"),
    "nav.retry": ("重試", "Retry"),
    "nav.menu": ("功能選單", "Campus services"),
    "liff.title": ("交給本汪查！ฅ'ω'ฅ", "Ask the campus assistant"),
    "liff.description": (
        "這個問題本汪會在網頁裡幫你查校園資料，還能看到我正在用哪些工具。",
        "I’ll look up campus information in web chat. You can see which tools I’m using.",
    ),
    "liff.open": ("在網頁中詢問", "Ask in web chat"),
    "system.title": ("系統訊息", "System message"),
    "onboarding.title": ("新手任務", "Getting started"),
    "onboarding.progress": ("新手任務進度", "Getting started checklist"),
    "onboarding.task": ("任務 {index}　{label}", "Task {index} · {label}"),
    "onboarding.start": ("開始任務 {index}", "Start task {index}"),
    "onboarding.bus": ("查一次校巴", "Check the campus shuttle"),
    "onboarding.library": ("查圖書館空間", "Check library spaces"),
    "onboarding.dining": ("逛一次學生餐廳", "Browse campus dining"),
    "onboarding.two_left": ("還有兩個，加油 ฅ'ω'ฅ", "Two more to go!"),
    "onboarding.one_left": ("最後一個了！", "One more to go!"),
    "onboarding.greeting_named": ("{name}，初次見面！ฅ'ω'ฅ", "Nice to meet you, {name}!"),
    "onboarding.greeting": ("嗨！初次見面 ฅ'ω'ฅ", "Hi! Nice to meet you!"),
    "onboarding.intro": (
        "我是清華校園情報員，來自清大學生會。\n查校巴、找座位、挑餐廳，都問本汪！",
        "I'm your campus assistant from the NTHU Student Association. Ask me about buses, study spaces or places to eat!",
    ),
    "onboarding.welcome": (
        "跟本汪試試這三個功能，就能獲得「清華通」稱號！",
        "Try all three features to earn the NTHU Campus Pro title!",
    ),
    "onboarding.reward": (
        "🎉 三個任務都試過一次了！\n\n本汪授予你稱號：\n🎓 清華通\n\n從今天起，校園大小事問本汪就對了。",
        "🎉 You tried all three tasks!\n\nYour new title:\n🎓 NTHU Campus Pro\n\nCome back anytime for help around campus.",
    ),
    "onboarding.invalid": (
        "🤔 沒有這個任務，輸入「@新手」重新開始",
        "🤔 Unknown task. Enter @onboarding to start over.",
    ),
}


def message(key, *, lang=None, **values):
    return tr(lang or current_locale.get(), *COPY[key]).format(**values)


# 僅用於主動選擇功能。返回、刷新與分頁即使指向同一指令，也不代替使用者發言。
CHOICE_TEXT = {
    "transport.open": ("我想查交通資訊", "How can I get around campus?"),
    "transport.shuttle": ("我想搭校巴！", "I’d like to take the campus shuttle."),
    "transport.city": ("幫我查新竹市公車", "Can you check the city buses?"),
    "transport.coach": ("豪泰 2011 還要等多久？", "When’s the next Howtai 2011?"),
    "transport.bike": ("哪裡可以借還 YouBike？", "Where can I rent or return a YouBike?"),
    "shuttle.notices": ("校巴最近有什麼公告？", "Any shuttle updates?"),
    "shuttle.main_map": ("我想看校本部路線圖", "Show me the main campus routes."),
    "shuttle.nanda_map": ("南大專車怎麼走？", "Show me the Nanda shuttle map."),
    "shuttle.timetable": ("我想看校巴班表", "Can I see the shuttle timetable?"),
    "info.open": ("校園最近有什麼新鮮事？", "What’s new on campus?"),
    "info.jobs": ("最近校內哪裡在徵人呀？", "Who’s hiring on campus?"),
    "info.arts": ("最近有什麼展覽或演出？", "Any exhibitions or shows coming up?"),
    "affair.open": ("我想查校務資訊", "Can you help me find campus services?"),
    "library.open": ("我想查圖書館資訊", "Can you help me with the library?"),
    "library.spaces": ("圖書館還有空位嗎？", "Is there space at the library?"),
    "library.news": ("圖書館最近有什麼消息？", "What’s new at the library?"),
    "laundry.open": ("洗衣機還有哪些是空的？", "Which washers are available?"),
    "dining.open": ("肚子餓了，吃什麼好？", "I’m hungry! Where should I eat?"),
    "dining.random": ("幫我挑一家吧！", "Pick a place for me!"),
    "dining.directory": ("我想看附近有什麼好吃的", "What can I eat nearby?"),
    "dining.days": ("週末有哪些餐廳有開？", "What’s open on weekends?"),
    "map.open": ("我想看校園地圖", "Can I see a campus map?"),
    "sports.open": ("體育場館現在人多嗎？", "Are the sports venues busy now?"),
    "magic.open": ("神奇海螺，陪我玩！", "Let’s play, Magic Conch!"),
    "magic.share": ("我想把你介紹給朋友！", "I’d like to introduce you to a friend!"),
    "magic.story": ("講個笑話給我聽吧！", "Tell me a joke!"),
    "magic.fortune": ("幫我抽個今日運勢！", "What’s my fortune today?"),
    "menu.open": ("你可以幫我做什麼？", "What can you help me with?"),
    "onboarding.start": ("用繁體中文開始吧！", "Let’s start in English!"),
    "onboarding.open": ("我想試試新手任務！", "Let’s try the starter tasks!"),
}


def choice_text(action: str, lang: str | None = None) -> str:
    return tr(lang or current_locale.get(), *CHOICE_TEXT[action])
