# 多模态数据集构建的抖音采集编排

这个仓库为多模态数据集构建准备抖音原帖、元数据、评论（含带上限的楼中楼）和视频文件。它是编排层：自己不实现签名和接口，而是调用外部的 MediaCrawler；某个作品的视频文件缺失、为空、过小或不能播放时，再按同一个作品 id 用 F2 或 yt-dlp 补一次。

作品、评论和视频都用抖音的 `aweme_id` / `item_id` 对齐，规范化后的字段名叫 `work_id`。

采集边界写在本仓库的 `AGENTS.md`。

## 合规说明

抖音没有对这种非官方采集提供稳定的公开授权。使用 MediaCrawler、F2 或 yt-dlp 抓取页面，可能违反抖音的服务条款；站点一改版，这些工具就会失效。

本仓库把这些工具接了起来，并用假数据跑通了编排、校验和回退。这不等于已经在目标机器上完成过登录后的实采，也不等于当前的抖音页面仍然接受这些工具。请只做小规模、非商业的学习研究，并自行判断是否符合平台规则和所在单位的要求。

不要把采集规模调大去扫全站。MediaCrawler 许可证明确禁止大规模爬取和对平台运营造成干扰。

## 不包含什么

- 不包含 MediaCrawler 的源码。请自行克隆到本仓库之外的目录。
- 不包含 F2 的源码。需要回退下载时再安装。
- 不使用 TikHub 或其他非官方付费聚合接口。
- 允许采集楼中楼，但必须保留真实的 `parent_comment_id`，不得用根帖或根评论顶替；每帖有上限，避免一次试爬膨胀。没有匹配到本批次原帖的评论不写入 `comments.jsonl`，可留在 `raw/` 或 `orphan_comments.jsonl`。
- 不把封面图当成视频已经下载成功。
- 不提交 Cookie、二维码登录目录或采集下来的作品数据。

## MediaCrawler 许可证

关键词搜索、作品详情、评论和媒体下载使用的是 Relakkes 的 MediaCrawler（<https://github.com/NanmiCoder/MediaCrawler>）。该项目使用 NON-COMMERCIAL LEARNING LICENSE 1.1，版权归 relakkes@gmail.com。下面是上游仓库 `LICENSE` 文件的全文，使用该软件即表示接受这些条款。本仓库的编排代码不替换该许可证。

```
NON-COMMERCIAL LEARNING LICENSE 1.1

Copyright (c) [2024] [relakkes@gmail.com]

WHEREAS:
1. The copyright owner owns and controls the copyright of this software and related documentation files (hereinafter referred to as the "Software");
2. The user wishes to use the Software for learning purposes;
3. The copyright owner is willing to authorize the user to use the Software under the conditions stated in this license;

NOW, THEREFORE, the parties, in compliance with relevant laws and regulations, agree to the following terms:

SCOPE OF AUTHORIZATION:
1. The copyright owner hereby grants any natural person or legal entity (hereinafter referred to as the "User") accepting this license a free, non-exclusive, non-transferable right to use, copy, modify, and merge the Software for non-commercial learning purposes, subject to the following conditions.

CONDITIONS:
1. The User must include the above copyright notice and this license statement in all reasonably prominent locations of the Software and its copies.
2. The Software is limited to learning and research purposes only, and may not be used for large-scale crawling or activities that disrupt platform operations.
3. Without the written consent of the copyright owner, the Software may not be used for any commercial purposes or to cause improper influence on third parties.

DISCLAIMER:
1. The Software is provided "AS IS," without warranty of any kind, express or implied, including but not limited to the warranties of merchantability, fitness for a particular purpose, and non-infringement.
2. In no event shall the copyright owner be liable for any direct, indirect, incidental, special, exemplary, or consequential damages (including, but not limited to, procurement of substitute goods or services; loss of use, data, or profits; or business interruption) however caused and on any theory of liability, whether in contract, strict liability, or tort (including negligence or otherwise) arising in any way out of the use of this Software, even if advised of the possibility of such damage.

APPLICABLE LAW:
1. The interpretation and enforcement of this license shall comply with local laws and regulations.
2. Any disputes arising from or related to this license shall be resolved through friendly negotiation between the parties; if negotiation fails, either party may submit the dispute to the people's court where the copyright owner is located for resolution.

This license constitutes the entire agreement between the parties regarding the Software, superseding and merging all prior discussions, communications, and agreements, whether oral or written.

非商业学习使用许可证 1.1

版权所有 (c) [2024] [relakkes@gmail.com]

鉴于：
1. 版权所有者拥有和控制本软件和相关文档文件（以下简称“软件”）的版权；
2. 使用者希望使用该软件进行学习；
3. 版权所有者愿意在本许可证所述的条件下授权使用者使用该软件；

现因此，双方遵循相关法律法规，同意如下条款：

授权范围：
1. 版权所有者特此免费授予接受本许可证的任何自然人或法人（以下简称“使用者”）非独占的、不可转让的权利，在非商业学习目的下使用、复制、修改、合并本软件，前提是遵守以下条件。

条件：
1. 使用者必须在软件及其副本的所有合理显著位置包含上述版权声明和本许可证声明。
2. 本软件仅限用于学习和研究目的，不得用于大规模爬虫或对平台造成运营干扰的行为。
3. 未经版权所有者书面同意，不得将本软件用于任何商业用途或对第三方造成不当影响。

免责声明：
1. 本软件按“现状”提供，不提供任何形式的明示或暗示保证，包括但不限于对适销性、特定用途的适用性和非侵权的保证。
2. 在任何情况下，版权所有者均不对因使用本软件而产生的，或在任何方式上与本软件有关的任何直接、间接、偶然、特殊、示例性或后果性损害负责（包括但不限于采购替代品或服务；使用、数据或利润的损失；或业务中断），无论这些损害是如何引起的，以及无论是通过合同、严格责任还是侵权行为（包括疏忽或其他方式）产生的，即使已被告知此类损害的可能性。

适用法律：
1. 本许可证的解释和执行应遵循当地法律法规。
2. 因本许可证引起的或与之相关的任何争议，双方应友好协商解决；协商不成时，任何一方可将争议提交至版权所有者所在地的人民法院诉讼解决。

本许可证构成双方之间关于本软件的完整协议，取代并合并以前的讨论、交流和协议，无论是口头还是书面的。
```

F2（<https://github.com/Johnserf-Seed/f2>）和 yt-dlp 各自有自己的许可证。本仓库只在视频文件不合格时调用它们的命令行，不内置其源码。

也可以把 MediaCrawler 加成本仓库的 submodule，而不是复制文件：

```bash
git submodule add https://github.com/NanmiCoder/MediaCrawler.git external/MediaCrawler
```

默认更推荐下面的本地目录方式。`external/` 已被忽略，这样 MediaCrawler 自己保存的浏览器登录态不会跟着本仓库提交。无论用哪种方式，都不要修改 MediaCrawler 仓库里的文件；编排层只在内存里改它的配置。

## 安装

需要 Python 3.10 或更高版本，以及 `ffprobe`（来自 FFmpeg，用来判断视频能不能播放）。推荐使用 Python 3.11 建立虚拟环境；系统自带的 3.14 可能和部分依赖不兼容。

先克隆本仓库：

```bash
git clone https://github.com/Oneone2008/douyin-crawl.git
cd douyin-crawl
```

Linux / macOS：

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

bash scripts/bootstrap_mediacrawler.sh
# 然后按 external/MediaCrawler 自己的 README 安装它的依赖。
```

Windows 请用「命令提示符」（cmd）。若 Python 3.11 已安装：

```cmd
git clone https://github.com/Oneone2008/douyin-crawl.git
cd /d douyin-crawl

py -3.11 -m venv .venv311
.venv311\Scripts\activate.bat
pip install -e ".[dev]"

git clone --depth 1 https://github.com/NanmiCoder/MediaCrawler.git external\MediaCrawler
```

然后按 `external\MediaCrawler` 自己的 README 安装它的依赖。若 `ffprobe` 不在 PATH 里，把它所在目录加进 PATH，或设置 `FFPROBE_BIN`。

视频回退是可选的。两个都没装时，不合格的视频会记入失败报告，不会用封面顶上。

```bash
pip install yt-dlp
pip install f2
```

如果 MediaCrawler 不在 `external/MediaCrawler`，设置：

```bash
export MEDIACRAWLER_HOME=/path/to/MediaCrawler
```

Windows cmd：

```cmd
set MEDIACRAWLER_HOME=D:\tools\MediaCrawler
```

自检不登录、不抓取：

```bash
python -m douyin_crawl doctor
```

## 登录和密钥

Cookie 与二维码登录态不要提交。

- 二维码登录：`--login qrcode`（默认）。浏览器数据会落在 MediaCrawler 自己的目录里，请让该目录留在本仓库之外。
- Cookie 登录：把 Cookie 放进环境变量，或放进仓库外的文件。

```bash
export DY_COOKIES='你的 Cookie'
# 或者
export DY_COOKIE_FILE="$HOME/.config/douyin-crawl/cookies.txt"
python -m douyin_crawl trial --keyword 人工智能 --login cookie
```

`.env.example` 里只有空变量名。复制成 `.env` 后可以放在仓库根目录，`.env` 已被忽略。程序不会在帮助文本、计划输出和 `report.json` 里打印 Cookie 内容。

CDP 默认关闭。只有显式设置 `DOUYIN_CRAWL_ENABLE_CDP=1` 时，编排层才会打开 MediaCrawler 的 CDP 并允许连接已有 Chrome。不设置或设为其他值时，即使 MediaCrawler 自己的默认是开启 CDP，也会被关掉，以免未开远程调试时一直等待、不弹出登录窗。

## 命令

试采是给第一次跑通准备的。默认 1 个关键词、最多 3 条作品、每条最多 10 条一级评论、最多 20 条楼中楼。作品数的硬上限是 5，这个上限不会被环境变量放宽。

MediaCrawler 的抖音搜索一页固定 10 条，上游还会把小于 10 的 `CRAWLER_MAX_NOTES_COUNT` 抬到 10。编排层不会因此多下载媒体或评论：只对前 `max_posts` 条作品拉视频和评论，多出来的搜索结果可以留在 `raw/`。采集过程中，MediaCrawler 日志会实时写入 `logs/mediacrawler.log`（长时间无输出时会写心跳），不必等到进程结束。

```bash
python -m douyin_crawl trial --keyword 人工智能 --dry-run
python -m douyin_crawl trial --keyword 人工智能 --max-posts 3
python scripts/trial_crawl.py --keyword 人工智能 --max-posts 3
```

`collect` 读取 JSON 配置。仓库里的 `config/collect.example.json` 同样是 3 条作品、1 个关键词，并默认打开楼中楼（每帖最多 20 条）。未设置 `DOUYIN_CRAWL_CONFIRM_LARGE_CRAWL=yes` 时，正式采集也不能超过试采规模。设置之后，单次仍限制在 30 条作品、3 个关键词、每条 100 条一级评论和 100 条楼中楼以内。再大的需求请分成多次，每次一个新批次。

```bash
python -m douyin_crawl collect --config config/collect.example.json --dry-run
python -m douyin_crawl collect --config config/collect.example.json
```

已经有 MediaCrawler 原始目录、只想整理对齐时：

```bash
python -m douyin_crawl normalize \
  --raw /path/to/mediacrawler-jsonl \
  --keyword 人工智能 \
  --max-posts 3 \
  --no-fallback
```

去掉 `--no-fallback` 后，不合格或尚未验证视频流的文件会尝试 F2，然后是 yt-dlp。未用 ffprobe 验证前，不会记为 `videos_ok`。

对已有批次里的视频补做流检测、不重新爬取：

```bash
python -m douyin_crawl verify-videos --batch data/batches/<批次目录>
```

`doctor` 会检查 Python 是否为 3.11+（并警告 3.14 和不是 `.venv311` 的环境）、ffprobe 是否找得到，以及 MediaCrawler 是否就绪。推荐使用 Python 3.11 虚拟环境（目录名可以是 `.venv311`）。可通过 `FFPROBE_BIN` 指定 ffprobe 路径。

退出码：

| 码 | 含义 |
| --- | --- |
| 0 | 计划已打印，或采集进程正常结束并写好批次 |
| 1 | `doctor` 没有找到 MediaCrawler |
| 2 | 参数、规模或外部目录不合法，还没有开始抓取 |
| 其他 | MediaCrawler 进程自己的退出码。批次和失败报告仍然保留 |

## 输出

每次运行新建一个目录，例如 `data/batches/20261203T120600Z_kw_ab12/`。已有目录不会被删除，也不会被覆盖。`data/batches/index.jsonl` 只追加，不重写旧行。这些结果默认不进 git。

```
data/batches/<批次>/
  manifest.json      开始、结束、关键词、退出码
  posts.jsonl        一条原帖一行
  comments.jsonl     已入库原帖的评论（含楼中楼）
  orphan_comments.jsonl  没有匹配到本批次原帖的评论，不计入 comments
  alignment.json     work_id -> 原帖、评论数、视频状态
  failures.jsonl     解析、截断、视频和回退失败
  report.json        计数和上面的对齐结果
  videos/<work_id>.mp4
  raw/mediacrawler/  MediaCrawler 的原始 jsonl 和它下载的媒体
  raw/fallback/      F2 或 yt-dlp 的原始下载
  logs/mediacrawler.log
```

超出本次条数上限的原帖和评论不会从 `raw/` 里删掉，只会在 `failures.jsonl` 里记 `truncated_by_limit`。

### 原帖字段

`posts.jsonl` 的每一行：

| 字段 | 含义 |
| --- | --- |
| `schema_version` | 目前是 `1` |
| `work_id` | 对齐用的作品 id，取 `aweme_id`，没有则取 `item_id` |
| `aweme_id` / `item_id` | 原始 id。两者都保留 |
| `text` | 原帖正文，优先 `desc` |
| `published_at` | 发布时间，数字时间戳会转成东八区 ISO |
| `collected_at` | 本批次开始整理的时间 |
| `aweme_url` | 作品页。缺失时补成 `https://www.douyin.com/video/<work_id>` |
| `aweme_type` | 抖音作品类型 |
| `nickname` | 昵称。新版 MediaCrawler 可能已经脱敏，这里不再还原 |
| `liked_count` `collected_count` `comment_count` `share_count` | 互动数，保持原文字 |
| `cover_url` | 封面地址，只作元数据 |
| `video_download_url` | MediaCrawler 记下的播放地址，通常会过期 |
| `source_keyword` | 搜索词 |
| `comment_ids` | 写进本批次的评论 id（先一级，再楼中楼） |
| `video` | 见下表 |

规范化结果不单独提取用户唯一 id、sec_uid、签名或头像。若外部工具把这些写进了原始文件，它们只留在本地的 `raw/` 里。

`video` 对象（`status` 为 `ok` 且 `verified` 为 true 才计入 `videos_ok`）：

| 字段 | 含义 |
| --- | --- |
| `status` | `ok` 表示 ffprobe 确认有视频流；`container_only` 表示只有容器特征、当时没有 ffprobe；`failed` 表示没有可用视频 |
| `path` | 相对批次目录的路径，例如 `videos/7123.mp4`。失败时是 `null` |
| `source` | `mediacrawler`、`f2` 或 `yt-dlp` |
| `bytes` | 文件大小 |
| `reason` | `ok`、`container_only`、`missing`、`empty`、`too_small`、`image_or_cover`、`bad_container`、`unplayable`、`fallback_failed` |
| `playable` | ffprobe 的结论。没跑解码器时是 `null` |
| `duration_sec` | 时长，读不到就是 `null` |
| `probe_tool` | `ffprobe`、`magic`、`stat` 或 `none` |
| `verified` | 只有解码确认后的视频才是 `true` |

封面、JPEG/PNG/GIF/WebP、空文件、小于 `min_video_bytes`（默认 32768 字节）的文件、以及 ffprobe 认为没有视频流的文件，都是失败。失败后才回退。回退也只接受同一个 `work_id` 的抖音作品页（`douyin.com` / `iesdouyin.com` / `v.douyin.com`）。

### 评论字段

`comments.jsonl` 只保留已入库原帖的评论，包括楼中楼。`parent_comment_id` 为 `0`、空，或等于自己的评论 id 时，视为一级（`level` 为 1）。楼中楼的 `parent_comment_id` 必须是真实父评论，不能用根帖或 `root_comment_id` 顶替。`level` 按这条父链计算。父评论因条数上限未入库时，该楼中楼留在 `raw/`，不改写父 id。

| 字段 | 含义 |
| --- | --- |
| `work_id` / `aweme_id` | 所属作品 |
| `comment_id` | 评论 id |
| `text` | 评论正文 |
| `published_at` | 发布时间 |
| `parent_comment_id` | 真实父评论 id；一级评论为 `0` |
| `level` | 1 表示一级，2 及以上为楼中楼 |
| `like_count` / `sub_comment_count` | 点赞数，以及这条下面还有多少条回复 |
| `nickname` | 昵称 |

没有匹配到本次原帖的评论写入 `orphan_comments.jsonl`（并在失败表记 `orphan_comment`），不进入 `comments.jsonl`，也不计入报告里的 `comments`。

## 失败报告

`failures.jsonl` 每行一个对象：

```json
{
  "work_id": "7123456789012345678",
  "stage": "video",
  "tool": "mediacrawler",
  "reason": "image_or_cover",
  "detail": "主视频不合格: video.mp4，1200 字节"
}
```

`stage` 可能是 `parse`、`search`、`comments`、`video`、`fallback`。`report.json` 汇总条数（`comments` 只统计已入库原帖的评论）、视频验证情况，以及每个 `work_id` 的对齐情况。MediaCrawler 进程失败时，`crawl_exit_code` 会写进同一份报告，已经落到磁盘的原始文件不会被清掉。

日志在 `logs/mediacrawler.log`，采集过程中实时写入，并同步打到标准输出。长时间没有新输出时会写一行心跳。如果子进程输出里带了 Cookie，写入日志前会替换成 `[已省略]`。

## 测试

单测不登录抖音，也不需要安装 MediaCrawler。

```bash
pip install -e ".[dev]"
pytest
```

测试覆盖：试采上限、楼中楼父链、孤儿评论不进入 `comments.jsonl`、未验证视频不得记为 `videos_ok`、`max_posts` 拦截、Cookie 脱敏、封面不算视频、按 `work_id` 对齐、回退文件并入同一 id、新批次不覆盖旧批次，以及一个假的 MediaCrawler 配置不会再次被命令行放宽。
