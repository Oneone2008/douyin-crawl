#!/usr/bin/env python3
"""试采入口。默认 1 个关键词、最多 3 条作品，允许带上限的楼中楼。

用法:
    python scripts/trial_crawl.py --keyword 人工智能
    python scripts/trial_crawl.py --keyword 人工智能 --max-posts 3 --dry-run
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from douyin_crawl.cli import main  # noqa: E402


if __name__ == "__main__":
    known = {"trial", "collect", "normalize", "doctor", "verify-videos"}
    if len(sys.argv) > 1 and sys.argv[1] in known:
        raise SystemExit(main(sys.argv[1:]))
    raise SystemExit(main(["trial", *sys.argv[1:]]))
