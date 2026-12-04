#!/usr/bin/env bash
# 把 MediaCrawler 克隆到仓库外的忽略目录。不把上游源码提交进本仓库。
set -euo pipefail

dest="${1:-external/MediaCrawler}"
repo="https://github.com/NanmiCoder/MediaCrawler.git"

if [[ -f "$dest/main.py" ]]; then
  echo "已存在，跳过克隆: $dest"
  exit 0
fi

mkdir -p "$(dirname "$dest")"
git clone --depth 1 "$repo" "$dest"
echo "已克隆到 $dest"
echo "接下来请按该目录自己的 README 安装依赖。本仓库不复制、不修改它的源码。"
echo "MediaCrawler 使用 NON-COMMERCIAL LEARNING LICENSE 1.1，仅限非商业学习研究。"
