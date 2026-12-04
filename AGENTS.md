# 采集约束

本仓库是面向多模态数据集构建的抖音编排层。后续修改请守住下面这些边界。

- 不要把 [MediaCrawler](https://github.com/NanmiCoder/MediaCrawler) 的源码复制进本仓库。它是外部依赖，放在 `MEDIACRAWLER_HOME` 或 `external/MediaCrawler`。使用时保留其 NON-COMMERCIAL LEARNING LICENSE 1.1 的署名和许可证全文（见 README）。
- 关键词搜索、作品详情、一级评论、楼中楼和媒体下载走 MediaCrawler。媒体下载打开。楼中楼默认允许，但必须保留真实的 `parent_comment_id`，不得用根帖或根评论顶替父评论；每帖楼中楼有上限，不要一次扫光所有回复。
- 上游 `media_platform/douyin/core.py` 会把小于一页的 `CRAWLER_MAX_NOTES_COUNT` 抬到 10。不要只靠这个配置限流。编排层必须在下载媒体和拉取评论时按 `max_posts` 截断；多余搜索结果可以留在 raw。若给 MediaCrawler 打了补丁，必须在编排层保留同等防护，避免一更新就失效。
- 视频缺失、为空、过小或不能播放时，才按同一作品 id 回退到 [F2](https://github.com/Johnserf-Seed/f2)，仍失败再用 yt-dlp。封面图不是视频成功。未用 ffprobe 验证视频流前，不得记为 `videos_ok`。
- 不使用 TikHub 或其他非官方付费聚合接口。
- Cookie、二维码登录态和密钥只放在被 gitignore 的本地文件或环境变量里，不写进命令行回显、报告和提交。
- CDP 默认关闭，只有显式设置 `DOUYIN_CRAWL_ENABLE_CDP=1` 才启用。
- `comments.jsonl` 只保留已入库原帖的评论。孤儿评论留在 raw 或 `orphan_comments.jsonl`。
- 不删除已经落下的批次。新的一次采集写入新的批次目录。
- 试采默认 1 个关键词、最多 3 条作品，硬上限 5 条。不要把默认值改成大规模爬取。
- 注释和面向使用者的说明用中文。
- 单测必须能在不登录抖音的情况下跑完。没有在目标机器上实际跑通的采集，不能写成已经成功。
