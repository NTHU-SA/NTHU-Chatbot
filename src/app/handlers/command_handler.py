import importlib
import inspect
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml
from linebot.v3.messaging import (
    Action,
    CarouselColumn,
    FlexMessage,
)

from log import logger
from src.app.handlers.postbacks import (
    ENGLISH_COMMANDS,
    DecodedPostback,
    button_action,
    decode,
    reply_language,
)
from src.core.locale import current_locale
from src.core.locale import message as copy
from src.core.locale import ui
from src.modules.menu_translations import MENUS, MODULES
from templates.messages.flex_theme import carousel_message, theme_signature


@dataclass
class MenuInfo:
    """選單資訊。"""

    title: str
    description: str
    actions: list[Action]
    image_url: str | None = None
    key: str | None = None


@dataclass
class Command:
    """指令定義。"""

    module: str
    names: list[str]
    function: Callable
    menu_info: MenuInfo | None = None


@dataclass
class ModuleConfig:
    """模組配置。"""

    commands: dict[str, Command] = field(default_factory=dict)
    default_menu: Callable | None = None
    default_reply: Callable | None = None


class CommandEvent:
    """命令事件。

    `run` 是呼叫端執行 `@` 指令的入口（聊天室的 `run_command`）。指令要轉跑另一個指令時
    （例如新手任務）用它，才會套用模組停用與使用統計；沒有時直接交給指令處理器。
    """

    def __init__(self, user_id, text, params, run=None):
        self.user_id = user_id
        self.message = text
        self.params = params
        self.run = run
        self.locale = current_locale.get()


class CommandHandlerError(Exception):
    """命令處理器基底例外類別"""

    pass


class ModuleNotFoundError(CommandHandlerError):
    """模組未找到例外"""

    def __init__(self, module_name):
        super().__init__(f"模組 {module_name} 未註冊")
        self.module_name = module_name


class CommandNotFoundError(CommandHandlerError):
    """指令未找到例外"""

    def __init__(self, prefix, command_name):
        super().__init__(f"找不到指令【{prefix}/{command_name}】")
        self.prefix = prefix
        self.command_name = command_name


class CommandHandler:
    """命令處理器。

    負責註冊、管理和執行來自不同模組的命令。
    透過載入設定檔進行初始化，並提供方法來註冊命令、處理訊息和產生選單。
    """

    def __init__(self, config_path: str = "bot_config.yaml"):
        """初始化命令處理器。"""
        self.modules: dict[str, ModuleConfig] = {}
        self.config = self._load_config(config_path)
        self.command_prefix = "@"
        self._initialize_module_mappings()
        self._menu_cache: dict[tuple[str, str], list[FlexMessage]] = {}
        self._menu_theme = theme_signature()

    def _initialize_module_mappings(self) -> None:
        """初始化模組名稱與前綴的映射關係。"""
        modules_config = self.config.get("modules", {})
        self.module_name_to_prefix = {
            module: info["prefix"] for module, info in modules_config.items() if "prefix" in info
        }
        self.prefix_to_module_name = {
            info["prefix"]: module for module, info in modules_config.items() if "prefix" in info
        }

    @staticmethod
    @lru_cache(maxsize=1)
    def _load_config(config_path: str) -> dict:
        """載入設定檔。

        使用 `lru_cache` 避免重複讀取設定檔，提升效能。
        """
        config_path_obj = Path(config_path)
        if not config_path_obj.exists():
            raise FileNotFoundError(f"設定檔不存在: {config_path}")

        with config_path_obj.open("r", encoding="UTF-8") as file:
            return yaml.safe_load(file)

    def add_command(self, name: str) -> Callable:
        """添加基礎命令裝飾器。

        用於註冊不帶選單資訊的命令。
        命令名稱可以使用 '|' 分隔多個名稱。
        """

        def decorator(func: Callable) -> Callable:
            module = self._get_module_name(func.__module__)
            if module not in self.modules:
                self.modules[module] = ModuleConfig()
            if isinstance(name, list):
                command_names = [n.strip() for n in name]
            else:
                command_names = [n.strip() for n in name.split("|")]
            command = Command(module=module, names=command_names, function=func)

            for cmd_name in command_names:
                self.modules[module].commands[cmd_name] = command

            self._clear_menu_cache(module)
            return func

        return decorator

    def add_command_with_menu(
        self,
        name: str | list[str],
        title: str,
        description: str,
        actions: list[Action],
        image_url: str | None = None,
        *,
        menu_key: str | None = None,
    ) -> Callable:
        """添加帶選單資訊的命令裝飾器。

        用於註冊帶有選單資訊的命令，例如標題、描述和操作。
        命令名稱可以使用 '|' 分隔多個名稱。
        """

        def decorator(func: Callable) -> Callable:
            module = self._get_module_name(func.__module__)
            if module not in self.modules:
                self.modules[module] = ModuleConfig()

            menu_info = MenuInfo(
                title=title,
                description=description,
                actions=actions,
                image_url=image_url,
                key=menu_key,
            )
            if isinstance(name, list):
                command_names = [n.strip() for n in name]
            else:
                command_names = [n.strip() for n in name.split("|")]
            command = Command(
                module=module,
                names=command_names,
                function=func,
                menu_info=menu_info,
            )
            for cmd_name in command_names:
                self.modules[module].commands[cmd_name] = command

            self._clear_menu_cache(module)
            return func

        return decorator

    def add_default_menu(self) -> Callable:
        """添加預設選單處理器裝飾器。

        用於註冊模組的預設選單處理函數。
        當使用者輸入模組前綴但沒有指定命令時，將會呼叫此函數。
        """

        def decorator(func: Callable) -> Callable:
            module = self._get_module_name(func.__module__)
            if module not in self.modules:
                self.modules[module] = ModuleConfig()
            self.modules[module].default_menu = func
            self._clear_menu_cache(module)
            return func

        return decorator

    def add_default_reply(self) -> Callable:
        """添加預設回覆處理器裝飾器。

        用於註冊模組的預設回覆處理函數。
        當使用者輸入的命令無法識別時，將會呼叫此函數。
        """

        def decorator(func: Callable) -> Callable:
            module = self._get_module_name(func.__module__)
            if module not in self.modules:
                self.modules[module] = ModuleConfig()
            self.modules[module].default_reply = func
            return func

        return decorator

    @staticmethod
    def _get_module_name(full_module_name: str) -> str:
        """從完整模組路徑中提取模組名稱。"""
        parts = full_module_name.split(".")
        if len(parts) >= 3:
            return parts[2]
        return ""

    def has_menu_info(self, module: str) -> bool:
        """檢查模組是否包含選單資訊。"""
        module_config = self.modules.get(module)
        if not module_config:
            return False
        return any(cmd.menu_info is not None for cmd in module_config.commands.values())

    def _create_carousel_column(self, command: Command) -> CarouselColumn:
        """創建輪播選單列。"""
        info = command.menu_info
        translation = MENUS.get(info.key) if current_locale.get() == "en" else None
        title, description, label = translation or (info.title, info.description, None)
        actions = []
        for action in info.actions:
            if action.type == "postback" and action.data.startswith("v="):
                spec = decode(action.data)
                actions.append(button_action(spec.action, label or action.label, **spec.params))
            else:
                actions.append(action.copy(update={"label": label}) if label else action)
        return CarouselColumn(
            title=title, text=description, actions=actions, thumbnail_image_url=info.image_url
        )

    async def auto_generate_default_menu(self, module: str) -> list[FlexMessage]:
        """自動生成預設選單。

        為指定模組自動生成輪播選單，顯示模組下所有帶有選單資訊的指令。
        """
        current_theme = theme_signature()
        if self._menu_theme != current_theme:
            self._menu_cache.clear()
            self._menu_theme = current_theme
        key = module, current_locale.get()
        if key in self._menu_cache:
            return self._menu_cache[key]

        module_config = self.modules.get(module)
        if not module_config:
            raise ModuleNotFoundError(module)

        prefix = self.module_name_to_prefix.get(module)
        if not prefix:
            raise ValueError(f"模組 {module} 未配置前綴")

        commands = {id(cmd): cmd for cmd in module_config.commands.values() if cmd.menu_info}
        menu_columns = [self._create_carousel_column(cmd) for cmd in commands.values()]

        if not menu_columns:
            raise ValueError(f"{prefix} 模組沒有可用的選單資訊")

        self._menu_cache[key] = [
            carousel_message(
                alt_text=ui(f"{prefix} 模組選單", MODULES.get(module, module)),
                columns=menu_columns[offset : offset + 12],
            )
            for offset in range(0, len(menu_columns), 12)
        ]
        return self._menu_cache[key]

    def _clear_menu_cache(self, module: str):
        """清除指定模組的選單快取。"""
        for locale in ("zh", "en"):
            self._menu_cache.pop((module, locale), None)

    def parse_command(self, message: str | DecodedPostback) -> tuple[str, str, str, dict]:
        """解析命令字串。

        從使用者輸入的訊息中解析出模組名稱、前綴、命令名稱和參數。
        支援解析 `key=value` 格式的參數。
        """
        if isinstance(message, DecodedPostback):
            module, prefix, name, _ = self.parse_command(message.command)
            return module, prefix, name, message.params | {"lang": message.lang}
        head, separator, tail = message.partition(" ")
        if head in ENGLISH_COMMANDS:
            message = ENGLISH_COMMANDS[head] + separator + tail

        if not message.startswith(self.command_prefix):
            return "", "", "", {}

        command_text = message[len(self.command_prefix) :]
        parts = command_text.split("/", 1)

        if len(parts) < 2:
            prefix, _, tail = parts[0].partition(" ")
            module = self.prefix_to_module_name.get(prefix, "")
            return (
                module,
                prefix,
                "",
                dict(pair.split("=", 1) for pair in tail.split() if "=" in pair),
            )

        prefix, command_string = parts

        params = {}
        command_name = ""

        param_delimiter_index = command_string.find(" ")
        if param_delimiter_index != -1:
            command_name = command_string[:param_delimiter_index].strip()
            params_string = command_string[param_delimiter_index:].strip()

            param_pairs = params_string.split(" ")
            for pair in param_pairs:
                if "=" in pair:
                    key, value = pair.split("=", 1)
                    params[key.strip()] = value.strip()
                elif pair:
                    # 不記錄參數與指令內容（隱私權政策：@ 指令只記錄使用的功能）
                    logger.warning("參數格式錯誤（缺少等號），已忽略")
        else:
            command_name = command_string.strip()

        module = self.prefix_to_module_name.get(prefix, "")
        if module == "map" and "query" in params:
            params["query"] = params["query"].replace("_space_", " ")
        return module, prefix, command_name, params

    async def execute_command(
        self,
        module: str,
        prefix: str,
        command_name: str,
        user_id: str,
        text: str,
        params: dict = None,
        run=None,
    ):
        """執行命令。

        根據解析出的模組名稱、命令名稱和參數，執行對應的命令函數。
        """
        if not module:
            raise ModuleNotFoundError("")

        module_config = self.modules.get(module)
        if not module_config:
            raise ModuleNotFoundError(module)

        command_event = CommandEvent(user_id=user_id, text=text, params=params or {}, run=run)
        # 只記錄模組名稱：指令名稱與參數都是使用者輸入的文字，不寫進 log
        logger.info("執行命令: {}", module)

        if not command_name:
            if module_config.default_menu:
                if inspect.iscoroutinefunction(module_config.default_menu):
                    return await module_config.default_menu(command_event)
                else:
                    return module_config.default_menu(command_event)
            if self.has_menu_info(module):
                return await self.auto_generate_default_menu(module)
            raise CommandNotFoundError(prefix, "")

        command = module_config.commands.get(command_name)
        if command:
            if inspect.iscoroutinefunction(command.function):
                return await command.function(command_event)
            else:
                return command.function(command_event)
        else:
            if module_config.default_reply:
                if inspect.iscoroutinefunction(module_config.default_reply):
                    return await module_config.default_reply(command_event)
                else:
                    return module_config.default_reply(command_event)
            raise CommandNotFoundError(prefix, command_name)

    async def process_message(self, message: str | DecodedPostback, user_id: str | None, run=None):
        """處理訊息入口。

        接收使用者輸入的訊息，解析命令並執行對應的處理函數。`run` 會交給指令的
        `CommandEvent.run`，見該處說明。
        """
        module, prefix, command_name, params = self.parse_command(message)
        explicit = message.lang if isinstance(message, DecodedPostback) else reply_language(message)
        lang = explicit or current_locale.get()
        token = current_locale.set(lang)
        try:
            text = message.command if isinstance(message, DecodedPostback) else message
            params = params | {"lang": lang}
            result = await self.execute_command(
                module, prefix, command_name, user_id, text, params, run
            )
            # A few legacy commands yield image messages.
            return list(result) if result and not isinstance(result, (str, list)) else result
        except ModuleNotFoundError as e:
            # 例外訊息含使用者輸入的指令文字：只記錄類型
            logger.warning("處理訊息失敗: {}", type(e).__name__)
            return ui("模組未找到，請確認指令是否正確。", "Unknown module. Check the command.")
        except CommandNotFoundError as e:
            logger.warning("處理訊息失敗: {}", type(e).__name__)
            return ui(
                f"找不到指令【{e.prefix}/{e.command_name}】，請確認指令是否正確。",
                "Unknown command. Please check and try again.",
            )
        except CommandHandlerError as e:
            logger.warning("處理訊息失敗: {}", type(e).__name__)
            return ui("指令處理錯誤，請稍後再試。", "Command failed. Please try again.")
        except Exception as e:
            logger.error("處理訊息時發生未預期錯誤: {}", type(e).__name__)
            return copy("error.unexpected")
        finally:
            current_locale.reset(token)


command_handler = CommandHandler()

for module_name in command_handler.config["modules"]:
    logger.debug(f"載入模組 {module_name}...")
    try:
        importlib.import_module(f"src.modules.{module_name}")
    except ImportError as e:
        logger.error(f"載入模組 {module_name} 失敗: {e}")
    logger.info(f"模組 {module_name} 載入完成")
