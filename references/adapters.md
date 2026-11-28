# 平台适配器与多模态实测口径

SKILL.md 只列命令；这里放 B 站、文搜图/图搜图/OCR、embedding/rerank 的实测细节与降级路径。

## B 站站内数据

`search.py` 只能拿二手文章；粉丝数/播放量等站内数据直连平台接口：

```bash
python scripts/platforms/bilibili.py card 517327498          # UP主：昵称/签名/粉丝数/投稿数/等级
python scripts/platforms/bilibili.py stat space.bilibili.com/517327498   # 粉丝/关注（relation/stat）
python scripts/platforms/bilibili.py view BV1GJ411x7h7       # 单视频：播放/点赞/投币/收藏/分享/弹幕/评论/时长/竖横屏
```

- 实测口径（2026-09-12）：card/stat 免签名直连；view 接口有风控（412），自动 Playwright 兜底（`via: "playwright"` 字段如实标注来源路径），首次会访问主站拿 buvid3 cookie。
- 站内搜索（wbi 签名）未实现，返回 `not_implemented` 并给替代方案（`search.py "关键词 site:bilibili.com"` 或 card/view 直连）。
- 高频调用会触发风控（-352/-412），串行+间隔使用；脚本已内置 0.3s 间隔。

## 三模态要点

- **文搜图**：先不带 `--out` 拿 URL 列表人工挑；确定要存的图再 `--out` 批量下载并校验大小 >0。每张图的来源页在 `source_page` 字段。
- **图搜文（OCR）**：默认 `--via vl`（视觉大模型，手写体/公式/复杂排版最强，自动压缩大图防中转丢图）；纯印刷体批量用 `--via easyocr`（零成本）。⚠️ 视觉模型转录存在随机性（同图两次输出可能不同），关键内容需二次核对；prompt 已强化“禁止改写/补充/推断标签”。
- **图搜图（本地图）**：百度识图 2026-09-13 实测可用——Playwright 完整上传交互（set_input_files）绕过旧 upload API 的 JS token 门槛，`/ajax/picsimi` 接口返回 30 条结构化相似图（缩略图 URL+尺寸），页面另带“相关商品/图片来源”；默认引擎已切新版。Yandex 需梯子+上传入口改版（弱），保留降级；搜狗识图已移除（入口下线，2026-09-29 清理）。备用路径：① 图搜文（OCR 提取关键词）→ 文搜图；② 本地相似检索（题图用 dhash，照片 phash）。
- **图搜图（公网图 URL，智谱 MCP 2026-09-27 新增）**：`--engine zhipu_image`（反向图搜）/ `zhipu_pages`（图出处）/ `zhipu_zoom --bbox`（区域放大），均 0.01 元/次、秒级返回（对比百度识图 Playwright 约 8s）。只吃公网可达的图片 URL——本地文件与 `data:` URI 均被服务端拒（实测），被墙站点图源（如 upload.wikimedia.org）服务端 HEAD 取不到同样被拒；本地文件仍走百度识图，或先上传图床拿 URL。返回含 `kind=visual_meta` 项（best_guess_labels + 带置信分的视觉实体）。⚠️ 中文图源命中弱（实测返回泛化英文实体），偏国际/英文图源。
- **文搜图**：`--engine zhipu` 可加智谱 MCP 一路（最多 5 条/次，0.01元/次）；注意其图片 URL 是智谱 CDN 代理链（带签名有效期）不是原图源站，且无 source_page——需要图源出处时用默认的 bing/baidu 引擎。

## embedding 与重排（默认关闭）

- **--rerank**：`search.py "查询词" --rerank` —— `/v1/rerank` 真端点（qwen3-rerank，2026-09-12 实测 200，分数区分度好）；端点失败自动回退查询-结果余弦重排。
- **--embed**：批量为结果附加向量，供语义去重/聚类（独立去重：`embed_results.py --dedup`，相似度 >0.92 判重）。
- 独立用法：`python scripts/embed_results.py --file 结果.json --rerank "查询词"`。
- key 来源：env `DEEPSEEK_API_KEY` → `secrets.json` 的 `deepseek` 键（兜底 `DMXAPI_KEY` / `.zcode` 配置；运行时读取，不落盘）。
