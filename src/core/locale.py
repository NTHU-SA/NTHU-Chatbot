"""LINE reply language scoped to a single command, including async child calls."""

from contextvars import ContextVar

current_locale = ContextVar("command_locale", default="zh")


def tr(lang: str, zh: str, en: str) -> str:
    return en if lang == "en" else zh


def ui(zh: str, en: str) -> str:
    return tr(current_locale.get(), zh, en)


COPY = {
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
    "onboarding.bus": ("查一次校車", "Check the campus shuttle"),
    "onboarding.library": ("看圖書館剩幾個位子", "Check library space availability"),
    "onboarding.dining": ("逛一次學生餐廳", "Browse campus dining"),
    "onboarding.two_left": ("還有兩個，加油 ฅ'ω'ฅ", "Two more to go!"),
    "onboarding.one_left": ("最後一個了！", "One more to go!"),
    "onboarding.greeting_named": ("{name}，初次見面！ฅ'ω'ฅ", "Nice to meet you, {name}!"),
    "onboarding.greeting": ("嗨！初次見面 ฅ'ω'ฅ", "Hi! Nice to meet you!"),
    "onboarding.welcome": (
        "我是清華校園情報員，學生會做的校園助手。\n\n"
        "本汪準備了三個新手任務，每個都試一次就是清華通了 👇\n其他功能都在下方選單。",
        "I’m the NTHU campus assistant from the Student Association.\n\n"
        "Try these three tasks to become a campus pro 👇\nFind more in the menu below.",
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
