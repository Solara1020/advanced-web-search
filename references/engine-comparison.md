# 引擎特性对比（agent 读此表后自行决定 --engine，2026-11-28 更新）

> 本文档是"判断引擎选择"的文档层落地（工单⑦）：多维对比 + 决策流程，均出自本机实测。
> 逐引擎细节与踩坑记录见 `engines.md`；本文只回答"这次该用哪个"。

## 一、文搜网引擎主表

| 引擎 | 费用 | 延迟(实测) | 摘要质量 | 原生时间过滤 | 发布时间字段 | 强项 | 弱项/已知故障 |
|---|---|---|---|---|---|---|---|
| tavily | 免费1000次/月 | 3.0s | 10/10 非空 | ✅ time_range(day/week/month/year) | ❌ | **官方页/英文命中率最高**，结果最干净 | 额度有限，别烧在泛查询 |
| zhipu | 0.01元/次 | 2.5s | 10/10 非空 | ✅ oneDay~oneYear（**开过滤后 link 全空→url_missing**） | ✅ | 平价主力；count 1-50；中文面全 | 部分查询服务端直接 0 条（报名类实测）；count 不精确 |
| zhipu_sogou | 0.05元/次 | 2.5s | 10/10 非空 | 同 zhipu | ✅ | 搜狗+腾讯生态内容面（官方宣称含知乎，**实测知乎 0 条**） | 5 倍价于 zhipu；按需 |
| bailian | 按次（控制台） | 4.4s | 10/10 非空 | ❌ | ❌ | 国内中文新闻/媒体面 | 与 enhanced 同账号重叠；无 count 参数 |
| enhanced_search | 按次（控制台） | 4.4s | 12/12 非空 | ❌ | ❌ | 固定 10 条精选，无脏结果 | "权威优先"实测打折（偏自媒体）；无 count |
| bing_html | 0 | 3.8s | 10/10 非空 | ❌ | ❌ | 免 key 综合面；技术/英文尚可；**cookie 预热+QBRE 治整页离题**（2026-10-01 实测，见 TROUBLESHOOTING） | 拆词重，别加引号；偶发离题已有预热兜底 |
| baidu_html | 0 | **1.2s（最快）** | 9/9 非空 | ❌ | ❌ | 免 key 中文面；国内政策/机构内容 | 依赖 Scrapling 指纹（改版风险自愈中）；结构改版需跟进 |
| ddg_html | 0 | — | — | ❌ | ❌ | 免 key 国际面 | ⚠️ 需梯子（vpn_engines 分流）；本次实测梯子未开连接被重置 |
| firecrawl | 免费1000 credits/月 | 9~16s | 10/10 非空（实测） | ❌ | ❌ | 免 key 中文面强，常直接命中 bwiki/网易 | 免 key 低速率；402/429 |
| exa | 免费$10/月≈2500 Lite | 待实测 | 待实测 | ✅ startPublishedDate | ✅ publishedDate | 英文/技术面，type=lite 成本低 | 需 key；无 key 402 |
| tinyfish | 免费12000次/天 | 待实测 | 待实测 | ✅ after_date/recency | ✅ date | 免费额度大，中英文均可 | 需 key；本机直连不稳 |
| wiki | 0.01元/次 | 6~30s（波动大） | 6/6 非空 | ❌ | ❌ | **百科词条权威定名**，200+ 语言，无广告 | **实体索引非全文**：命中窄、排序偶错；延迟不稳定 |

## 二、图搜图通道对比（p~p）

| 通道 | 费用 | 延迟 | 入参 | 强项 | 短板 |
|---|---|---|---|---|---|
| 百度识图（baidu_image） | 0 | ~8s | **本地文件** | 本地图唯一稳定通道，30 条结构化相似图 | Playwright 重；无标题语义 |
| 智谱 zhipu_image | 0.01元/次 | 2-4s | **公网图 URL** | 秒级；带视觉实体标签+置信分+最佳猜测 | 本地文件/data:URI 被拒；被墙图源 HEAD 超时被拒；中文图源命中弱 |
| 智谱 zhipu_pages | 0.01元/次 | 2-4s | 公网图 URL | 图"出自哪个网页"溯源 | 同上 |
| 智谱 zhipu_zoom | 0.01元/次 | 2-4s | 公网图 URL + bbox(0-999) | 整图搜不到时框局部再搜 | 需先知道框哪 |
| 本地 dhash/phash | 0 | <1s | 本地目录 | 离线精确重复检测 | 只认近重复，非语义相似 |

## 三、决策流程（按顺序问自己）

0. **查询里是标识符吗？**（BV 号/公网图 URL/词条名）→ 直接走专用通道：`platforms/bilibili.py` / `similar_image_web.py --engine zhipu_*` / `--engine wiki`，别拿通用引擎硬搜。
1. **要的是百科级定名/背景？**（"XX是什么/某人是谁"）→ `--engine wiki`，配合通用引擎并看。别用它查时效政策。
2. **要官方页/必须权威？** → 默认池（tavily 头位）或 `--engine tavily,bailian`；配 `rescore_domains`。
3. **要最近 N 天？** → `--engine zhipu --days N`（唯一全免费额度外的原生时间过滤；tavily 也可但烧额度）。HTML 引擎没这能力，别伪装。
4. **日常中文泛查询/批量轮换？** → `--engine bing_html,baidu_html --fuse 2`（零成本）；看到 `quality_notes` 占榜告警立即换说法重搜。
5. **数据要引用/核验？** → `--cross-verify 3 --engine bing_html,baidu_html,zhipu`（约 0.01 元），看 consensus.level 与 number_consensus；关键数字仍须回官方源。
6. **找图？** → 文搜图默认 `bing,baidu`；要标题语义/去重面加 `zhipu`（0.01元）。本地图反查 → `baidu_image`；公网 URL → `zhipu_image`；要出处 → `zhipu_pages`。
7. **重复查询/调试循环？** → 不用管，缓存 6h 自动兜（省按次费）；时效敏感手动 `--no-cache`。

## 四、组合配方（实测可复制）

| 场景 | 命令 | 成本/次 |
|---|---|---|
| 关键数据核验（要引用的数字/结论） | `search.py "2026 XX 分数线" --cross-verify 3 --engine bing_html,baidu_html,zhipu --no-ads` | ≈0.01元 |
| 官方文件原文 | `search.py "site:gov.cn 关键词" --engine tavily` 或默认池 | 0~免费额度 |
| 最近一周教育新闻 | `search.py "关键词" --engine zhipu --days 7` | 0.01元 |
| 批量收集（>30条） | 免 key 引擎 + 查询变体轮换（见 engines.md 分页表） | 0 |
| 零成本中文泛查询（带免费额度兜底） | `search.py "关键词" --engine firecrawl,bing_html,baidu_html --fuse 2` | 0（Firecrawl 免费额度内） |
| 图片溯源 | `similar_image_web.py "https://图.png" --engine zhipu_pages` 后 `--engine zhipu_zoom --bbox` 收窄 | 0.01~0.02元 |

## 五、已知故障模式速查（出现即知原因）

| 现象 | 根因 | 处置 |
|---|---|---|
| bing 返回整页同一杂站 | 引擎侧 SEO 农场占榜（可复现） | **已修：cookie 预热+form=QBRE**（2026-10-01）；quality_notes 保留兜底；换查询说法仍有效 |
| zhipu 同题有时 0 条 | 服务端行为（报名类查询实测 5/5） | 换措辞或换引擎，自动降级已有 |
| zhipu + --days 全部 url_missing | 服务端 recency 模式不回 link（2026-09-29 裸测定位） | 标题/日期可用；用标题回搜溯源 |
| ddg 连接被重置 | 梯子未开 | 开梯子或不用 |
| wiki 延迟忽快忽慢（6~30s） | broker 侧波动 | 超时默认 90s；急用别排首位 |
