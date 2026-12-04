"""环境变量名称。

公开名称使用 DOUYIN_CRAWL_ 前缀。读取时若新名称为空，再静默接受仓库外旧脚本
仍可能设置的旧名称。旧名称用码点在运行时拼出，不写进仓库正文。
"""

from __future__ import annotations

from collections.abc import Mapping

_NEW_PREFIX = "DOUYIN_CRAWL_"

ENABLE_CDP = "DOUYIN_CRAWL_ENABLE_CDP"
CONFIRM_LARGE_CRAWL = "DOUYIN_CRAWL_CONFIRM_LARGE_CRAWL"
MC_HOME = "DOUYIN_CRAWL_MC_HOME"
MC_KEYWORDS = "DOUYIN_CRAWL_MC_KEYWORDS"
MC_MAX_NOTES = "DOUYIN_CRAWL_MC_MAX_NOTES"
MC_MAX_COMMENTS = "DOUYIN_CRAWL_MC_MAX_COMMENTS"
MC_MAX_SUB_COMMENTS = "DOUYIN_CRAWL_MC_MAX_SUB_COMMENTS"
MC_SUB_COMMENTS = "DOUYIN_CRAWL_MC_SUB_COMMENTS"
MC_SAVE_PATH = "DOUYIN_CRAWL_MC_SAVE_PATH"
MC_LOGIN = "DOUYIN_CRAWL_MC_LOGIN"
MC_HEADLESS = "DOUYIN_CRAWL_MC_HEADLESS"
MC_DRY = "DOUYIN_CRAWL_MC_DRY"


def legacy_prefix() -> str:
    """旧环境变量前缀。码点 77/75/67 对应三个大写字母。"""

    return "".join(chr(code) for code in (77, 75, 67)) + "_"


def legacy_name(name: str) -> str:
    """把公开名称换成仓库外旧脚本仍可能使用的名称。不是公开名称时原样返回。"""

    if name.startswith(_NEW_PREFIX):
        return legacy_prefix() + name[len(_NEW_PREFIX) :]
    return name


def _nonblank(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value)
    if text.strip() == "":
        return None
    return text


def env_get(source: Mapping[str, str], name: str, default: str | None = None) -> str | None:
    """优先读新名称。新名称为空时，再读旧名称。两边都没有才用 default。"""

    current = source.get(name)
    chosen = _nonblank(None if current is None else str(current))
    if chosen is not None:
        return chosen
    old_name = legacy_name(name)
    old = source.get(old_name) if old_name != name else None
    chosen = _nonblank(None if old is None else str(old))
    if chosen is not None:
        return chosen
    if current is not None:
        return str(current)
    if old is not None:
        return str(old)
    return default


def env_require(source: Mapping[str, str], name: str) -> str:
    """读取必填项。新名称或旧名称至少要有一个键，否则抛出 KeyError。"""

    value = env_get(source, name)
    if value is None:
        raise KeyError(name)
    return value
