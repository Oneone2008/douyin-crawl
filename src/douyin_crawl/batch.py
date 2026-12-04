"""批次目录。新数据只新建目录，不删除已有批次。"""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from pathlib import Path


def _slug(keyword: str) -> str:
    ascii_chars = [ch.lower() for ch in keyword if ch.isascii() and ch.isalnum()]
    if ascii_chars:
        return "".join(ascii_chars)[:24]
    # 中文关键词不进目录名，避免个别文件系统编码出问题。原文写在 manifest 里。
    return "kw"


def create_batch_dir(out_root: Path, keyword: str) -> Path:
    """创建空的新批次目录。目录已存在时换一个名字，从不覆盖、从不删除。"""

    out_root.mkdir(parents=True, exist_ok=True)
    slug = _slug(keyword)
    for _ in range(10):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = out_root / f"{stamp}_{slug}_{secrets.token_hex(2)}"
        try:
            path.mkdir(parents=False, exist_ok=False)
        except FileExistsError:
            continue
        (path / "videos").mkdir()
        (path / "logs").mkdir()
        (path / "raw").mkdir()
        return path
    raise RuntimeError(f"无法在 {out_root} 下创建新批次目录")


def append_index(out_root: Path, record: dict) -> None:
    """只追加一行。不重写、不截断已有索引。"""

    out_root.mkdir(parents=True, exist_ok=True)
    index = out_root / "index.jsonl"
    with index.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def write_jsonl(path: Path, rows: list[dict]) -> None:
    if path.exists():
        raise FileExistsError(f"{path} 已存在。请新建批次，不要覆盖已整理的记录。")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_json(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{path} 不是 JSON 对象")
    return payload


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        if isinstance(item, dict):
            rows.append(item)
    return rows


def replace_jsonl(path: Path, rows: list[dict]) -> None:
    """覆盖写入 jsonl。只用于更新已有批次的评论或失败账，不用来新建规范化表。"""

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(path)
