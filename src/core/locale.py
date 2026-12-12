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
        "本汪幫你找到了以下校內工讀資訊！",
        "Here are the campus job openings I found!",
    ),
    "result.arts": ("本汪幫你找到了這些校園藝文活動！", "Here are the campus arts events I found!"),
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
    "result.random": ("本汪幫你挑了一家，今天試試看？", "How about this spot for your next meal?"),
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
