"""Cookie 与环境变量。日志里只允许出现“已设置/未设置”，不出现内容。"""

from __future__ import annotations

import os
from pathlib import Path


def load_dotenv(path: Path) -> None:
    """读取 KEY=VALUE。已存在的环境变量不覆盖。忽略空行和注释。"""

    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def cookie_status() -> str:
    if os.environ.get("DY_COOKIES", "").strip():
        return "已设置"
    cookie_file = os.environ.get("DY_COOKIE_FILE", "").strip()
    if cookie_file and Path(cookie_file).is_file():
        return "已设置文件"
    if cookie_file:
        return "文件路径已填写但文件不存在"
    return "未设置"


def read_cookie() -> str:
    """给子进程用的 Cookie 字符串。调用方不得把它写进日志或批次报告。"""

    inline = os.environ.get("DY_COOKIES", "").strip()
    if inline:
        return inline
    cookie_file = os.environ.get("DY_COOKIE_FILE", "").strip()
    if not cookie_file:
        return ""
    path = Path(cookie_file)
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8").strip()


def redact(text: str, secrets: list[str]) -> str:
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "[已省略]")
    return redacted
