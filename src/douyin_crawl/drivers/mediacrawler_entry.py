"""在 MediaCrawler 目录的进程里改内存配置并启动。

这个文件不修改 MediaCrawler 仓库中的任何文件。
Cookie 只从环境变量 DY_COOKIES 读取，不会写进标准输出。
对 max_posts 和楼中楼上限的拦截见 guards.py，属于运行时补丁。
"""

from __future__ import annotations

import asyncio
import os
import sys
from types import SimpleNamespace

from douyin_crawl.envnames import (
    ENABLE_CDP,
    MC_DRY,
    MC_HEADLESS,
    MC_HOME,
    MC_KEYWORDS,
    MC_LOGIN,
    MC_MAX_COMMENTS,
    MC_MAX_NOTES,
    MC_SAVE_PATH,
    MC_SUB_COMMENTS,
    env_get,
    env_require,
)


def _truthy(value: str | None, default: bool = False) -> bool:
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def apply_config(config_module, env: dict) -> None:
    """把本次采集约束写进 MediaCrawler 的 config 模块。"""

    modules = [config_module]
    try:
        import importlib

        modules.append(importlib.import_module("config.base_config"))
    except Exception:
        pass
    for module in modules:
        _apply_one(module, env)


def _apply_one(module, env: dict) -> None:
    module.PLATFORM = "dy"
    module.CRAWLER_TYPE = "search"
    module.KEYWORDS = env_require(env, MC_KEYWORDS)
    module.CRAWLER_MAX_NOTES_COUNT = int(env_require(env, MC_MAX_NOTES))
    module.CRAWLER_MAX_COMMENTS_COUNT_SINGLENOTES = int(env_require(env, MC_MAX_COMMENTS))
    module.ENABLE_GET_COMMENTS = True
    module.ENABLE_GET_SUB_COMMENTS = _truthy(env_get(env, MC_SUB_COMMENTS), default=True)
    if hasattr(module, "ENABLE_GET_MEDIA"):
        module.ENABLE_GET_MEDIA = True
    if hasattr(module, "ENABLE_GET_MEIDAS"):
        module.ENABLE_GET_MEIDAS = True
    if not hasattr(module, "ENABLE_GET_MEDIA") and not hasattr(module, "ENABLE_GET_MEIDAS"):
        module.ENABLE_GET_MEDIA = True
    module.SAVE_DATA_OPTION = "jsonl"
    module.SAVE_DATA_PATH = env_require(env, MC_SAVE_PATH)
    module.LOGIN_TYPE = env_get(env, MC_LOGIN, "qrcode") or "qrcode"
    module.COOKIES = env.get("DY_COOKIES", "")
    module.HEADLESS = (env_get(env, MC_HEADLESS, "0") or "0") == "1"
    if hasattr(module, "CDP_HEADLESS"):
        module.CDP_HEADLESS = module.HEADLESS
    module.MAX_CONCURRENCY_NUM = 1
    if hasattr(module, "ENABLE_GET_WORDCLOUD"):
        module.ENABLE_GET_WORDCLOUD = False
    if hasattr(module, "ENABLE_IP_PROXY"):
        module.ENABLE_IP_PROXY = False
    if hasattr(module, "START_PAGE"):
        module.START_PAGE = 1
    try:
        sleep_value = float(getattr(module, "CRAWLER_MAX_SLEEP_SEC", 2))
    except (TypeError, ValueError):
        sleep_value = 2
    module.CRAWLER_MAX_SLEEP_SEC = max(2.0, sleep_value)
    # MediaCrawler 默认会开启 CDP 并连接已有 Chrome；未开远程调试时会一直等待、不弹登录窗。
    # 只有显式设置 DOUYIN_CRAWL_ENABLE_CDP=1 才启用 CDP。默认关闭。
    if hasattr(module, "ENABLE_CDP_MODE"):
        enabled = (env_get(env, ENABLE_CDP, "0") or "0").strip() == "1"
        module.ENABLE_CDP_MODE = enabled
        if hasattr(module, "CDP_CONNECT_EXISTING"):
            module.CDP_CONNECT_EXISTING = enabled


def dry_summary(config_module) -> str:
    media = getattr(config_module, "ENABLE_GET_MEDIA", None)
    legacy = getattr(config_module, "ENABLE_GET_MEIDAS", None)
    cookies = "已设置" if getattr(config_module, "COOKIES", "") else "未设置"
    lines = [
        f"platform={config_module.PLATFORM}",
        f"keywords={config_module.KEYWORDS}",
        f"max_notes={config_module.CRAWLER_MAX_NOTES_COUNT}",
        f"max_comments={config_module.CRAWLER_MAX_COMMENTS_COUNT_SINGLENOTES}",
        f"sub_comments={str(config_module.ENABLE_GET_SUB_COMMENTS).lower()}",
        f"get_media={media}",
        f"get_medias_legacy={legacy}",
        f"save_option={config_module.SAVE_DATA_OPTION}",
        f"login={config_module.LOGIN_TYPE}",
        f"cookies={cookies}",
    ]
    return "\n".join(lines)


def run() -> int:
    home = env_get(os.environ, MC_HOME, "") or ""
    if not home:
        print(f"缺少 {MC_HOME}", file=sys.stderr)
        return 2
    sys.path.insert(0, home)
    os.chdir(home)
    import config  # MediaCrawler 的配置包。路径由上面的插入决定。

    apply_config(config, os.environ)
    if env_get(os.environ, MC_DRY, "") == "1":
        print(dry_summary(config))
        return 0

    from douyin_crawl.drivers.guards import install_mediacrawler_guards

    for note in install_mediacrawler_guards(os.environ):
        # install 函数已经打印；这里再写到 stderr 便于日志里看到。
        print(note, file=sys.stderr)

    import cmd_arg

    async def _parsed_without_cli(argv=None):
        # main() 会再次解析命令行并覆盖刚刚写入的限制。这里拦住它。
        return SimpleNamespace(init_db=None)

    cmd_arg.parse_cmd = _parsed_without_cli
    import main as mc_main

    result = mc_main.main()
    if asyncio.iscoroutine(result):
        asyncio.run(result)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except KeyboardInterrupt:
        raise SystemExit(130)
