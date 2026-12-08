"""LINE reply language scoped to a single command, including async child calls."""

from contextvars import ContextVar

current_locale = ContextVar("command_locale", default="zh")


def ui(zh, en):
    return en if current_locale.get() == "en" else zh
