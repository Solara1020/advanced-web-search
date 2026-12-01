# HISTORY — 这个工具箱的完整历程

> 这里写的是**故事**：为什么这么改、踩了什么坑、哪一次失败改变了设计。逐版本的字段级变更记录在 [`releases/`](releases)，两者不重复。
>
> 前半段（起源与前身）来自作者的回忆，后半段（v1 之后）有开发日志逐条佐证。行文（作者的话以外的部分）大部分由 AI 代笔，事实与取舍经作者审定。
>
> 它不是一次写成的：从另一个平台的旧工作流迁移而来，跑不通，推倒重写，然后在一次次真实使用、踩坑与做减法里长成现在的样子。

## 版本时间线

| 版本 | 日期 | 主题 | 一句话 |
|---|---|---|---|
| 前身 | 2026-08 之前 | OpenClaw 旧工作流 | 引擎单、过滤法则、embedding/rerank 理念成形，迁移后跑不通 |
| v1 | 2026-08-23 | 从零重写 | 免 key 四通道；SKILL.md + references + config 三层结构定型 |
| v2 | 2026-08-30 | 多引擎与深度研究 | 八引擎池、梯子分流、密钥治理；Planner/Writer 调研框架 |
| v2.1 | 2026-09-12 | 质量层 | rerank 真端点、jieba 分档、百度根治、StealthyFetcher、B 站适配器 |
| — | 2026-09-13 | 通用化拐点 | 定位改为通用工具；四模态落地；"诚实降级"成为原则 |
| v3 | 2026-09-22 | 智谱生态 | 智谱双引擎、文搜视频、图像搜索 MCP 接入 |
| v3.1 | 2026-09-28 | 可信层 | MCP broker 通用层、共识检测、广告过滤、占榜告警 |
| v3.2 | 2026-09-29 | 收尾定版 | 缓存、端点参数化、MIT、做减法到 9 引擎 |
| — | 2026-09-30 | 开源 | 独立仓库首发 |
| v3.3.x | 2026-10 | 第一位真实用户 | frontmatter 静默事故、数据目录搬家、仓库卫生 |
| v3.4.0 | 2026-11-22 | 真实环境打磨 | 零相关救援、控制台编码、`--out`、正文主体识别 |
| v3.5.0 | 2026-11-28 | 成本与可观测 | 免费额度扩三家、`route` 链路、成本护栏、CI |
| v3.6.0 | 2026-11-28 | 多 Agent 可追溯 | trace 上下文、日志 schema v2、缓存 WAL |
| v3.7.0 | 2026-11-28 | 规范合规 + 触发评测 | SKILL.md 瘦身到 4.5k tokens、L1 样本与记分器 |
| v3.7.1 | 2026-11-30 | 反爬墙识别 | 重试分类、挑战页识别、B 站风控分类、上传校验 |
| v3.7.2 | 2026-11-30 | LLM 依赖清零 | skill 不再持 LLM key，编排/重排/视觉转录归 harness |
| v3.7.3 | 2026-12-01 | 装得上、读得懂 | 多 agent 安装脚本、OCR 语言名修复、中英双版文档 |

## 起源 · 作者的话

这个 skill 最早来源于我在本地虚拟机部署的 OpenClaw 小龙虾。
当时不想配置繁琐的 API，就想在本地实现联网搜索。最早圈定的引擎单是
**搜狗、百度、必应、谷歌和 DuckDuckGo**，并且那时候就搞了很多过滤法则——
时间、来源、文件格式等等，大致都是在那个阶段完成的；也是那个时候，
就引入了 embedding 和 rerank，为了让 AI 更好地读取搜索结果。

后来我的 OpenClaw 小龙虾项目被遗弃了，转而使用更偏 Vibe Coding 的工具，
前后用过 Trae、Qoder，最后一直到现在用的都是 ZCode~~——还是挺好用的，值得安利~~（后面 dsh 出了这才是唯一真神，然后回流了一波 trae 每日免费额度不要白不要）。

再后来我发现走 API 可能拿到更多、更好的结果，整体体验其实更好，没有想象中那么麻烦，
就做了一个调用百炼 web-search 的 skill，经过了一些简单迭代。
然后我想起了最开始部署在小龙虾上的那一个：**advanced-web-search**。
是的，它最开始就叫这个名字——从一开始，我就想让它尽善尽美、作为主力使用。
于是我把二者合并到了一起，与此同时强化了网页读取的能力；
而后不久引入了 deep-search 框架。当时其实就是为了升级这个 skill 而引入的这个框架，
但后来这个框架确实帮我做了不少事情。
简单说一下这个 deep-search 就是单独搞了一个并行 agent
做任务拆解、数据整合等等工作。

再后来，偶然间我在 B 站看到了开源项目 Scrapling，启发非常大，
借此大幅度提升了反抓取能力。近期又引入了智谱生态的许多内容——
图像搜索、文本搜索，还有里面的 Wiki、搜狗引擎等等（可以去 BigModel 的
MCP 广场自行看看）。本来还想引入 AMiner 学术搜索，但可能现在用处不大，最后放弃了。

（说明：deep-search 即后来的 `deep_search.py`，已于 v3.7.2 移出 skill，转而由调用方 harness 编排。下同。）

## 前身 · 旧工作流时期（2026 年 8 月下旬之前）

最早版本为 OpenClaw 平台编写——web_search MCP、sessions_spawn、openclaw.json 那一套。
迁移到新环境后完全跑不通。**那份"跑不通"是重写的起点。**
作者回忆中的引擎单、过滤法则（时间/来源/文件格式）与 embedding/rerank 理念，
都在这个时期成形——它们没有随迁移丢失，而是成了后来每一次重写的底稿。

## v1 · 从零重写（2026-08-23）

- 弃用跑不通的旧版，按 skill 方法论重构：**免 key 四通道**——Bing/DDG HTML 搜索、
  文搜图、easyocr OCR、本地 phash/dhash 图搜图。
- 结构定型：SKILL.md 单层 16KB → "SKILL.md ~100 行 + references/ + config.json 可选层"，
  这个三层结构沿用至今。
- 回忆中的 embedding/rerank 理念在这一版落地：embedding/rerank 接入 DMXAPI
  （模型选型、密钥从运行时配置读取，不落盘）。
- 首日实测：精确引号命中目标官网、OCR 一字不差；也记下第一条踩坑——
  Bing 对复合中文词拆词严重。
- 同期百炼 MCP 版旧搜索工具退役备份——那段时间自制技能尚未完全就位，
  本机一度没有任何联网搜索能力；它后来在 v2 阶段被恢复，
  并真正完成与自制版的"合并"（见下）。

## v2 · 多引擎与深度研究（2026-08-30）

- 九组调研定格局：搜索 API / MCP / 原生工具 / agent 内置四条路径；
  Bing Web Search API 已于 2025-08-11 全球退休——自研通道因此更显必要。
- 百炼 web-search 以 **bailian 引擎**的身份并入了 advanced-web-search——
  作者说的"把二者合并"，在日志里就发生在这一批（百炼 skill 本身也被恢复，
  与自制版并存到开源前的退役，见 v3.2）。
- 八引擎池 + 梯子分流 + 密钥治理（硬编码清零）。
- **deep_search 完整版**：Planner DAG 拆解 → 并发执行 → 缺口轮补搜 → Writer 带引用报告，
  三重预算硬约束。作者说"当时就是为了升级这个 skill 而引入"——
  后来它确实帮了很多忙：并行 agent 做任务拆解与数据整合，
  这套预算思想也成了整个项目防失控的底座。
- 首批踩坑入档：`.format()` 解析 JSON 花括号致 Planner 静默降级、思考模型吃光
  max_tokens、环境变量进程边界。
- 选型原则确立：不绑单一厂商、免费引擎兜底、垂直数据源不进池。

## v2.1 · 质量层（2026-09-12）

- 五项升级全部来自真实使用反馈：rerank 真端点、jieba 相关性分档（relevant_count/--strict）、
  百度根治（TLS 指纹 + mu 属性直出真实 URL + class-free 摘要）、read_page 第四层
  StealthyFetcher（反检测过 Cloudflare）、B站站内数据适配器。
- **Scrapling 就是这一批进来的**：作者在 B 站偶然看到这个开源项目，启发非常大——
  TLS 指纹、StealthyFetcher 反检测浏览器、class-free 解析理念由此引入，
  反抓取能力上了一个大台阶。
- deep_search 接入多引擎融合与相关性守门（P0 遗留清零）。
- `secrets.json` 密钥层：换环境整个目录拷走即带走密钥。
- **"诚实降级"从此成为原则**：搜狗滑块验证码无法自动化，就明说不行，不假装可用。

## 通用化拐点（2026-09-13）

- 定位修正：这是通用搜索工具，不绑定任何具体使用场景；选型路由按信息类型组织。
- 全功能盘点补漏：系统 Chrome 替代缺失的 playwright chromium、Jina 显式 key 支持。
- 四项多模态落地：百度识图 Playwright 上传破局、文搜图双引擎、OCR 视觉大模型通道、
  截图增强。
- EnhancedSearch 第七引擎接入（"权威站点优先"的宣传实测打折——如实记录，
  不替厂商圆场）。

## v3 · 智谱生态（2026-09-22/23）

- 一张手写便签的 11 项工单启动升级；35 块市场截图全量 OCR 调研。
- 智谱双引擎接入（search_std 平价主力 + sogou 索引档）；参数实测纠正：
  `search_intent=true` 会导致 0 条、count 不精确、"知乎覆盖"宣传实测未兑现
  （对照实验证明过滤机制本身正常——宣传与实测冲突时，并列记录，不下断言）。
- 文搜视频通道（Bing 视频）落地。
- 图像搜索 MCP 被发现（5 个工具全 0.01 元/次）。

## v3.1 · 新数据源 + 结果可信层（2026-09-28）

- MCP broker 通用层打通，三个坑入档：SSE 响应按 id 取事件、强制 utf-8 解码、
  `json.loads(strict=False)`。
- Wikimedia 百科引擎（实体索引、非全文检索——边界如实记录）。
- 图像搜索四工具接入：反向图搜 / 图出处 / 区域放大；
  硬约束实测得出：只吃公网可达图 URL，本地文件自动降级百度识图。
- **`--cross-verify` 多引擎共识检测**：标注每条结果被几家引擎共同命中 +
  跨引擎数字共识；同时诚实写下现实预期——"2 家共同命中是常见上限"。
- **招生广告/软文过滤**：多信号判定 + 权威站豁免。误杀官方新闻稿的教训，
  直接促成了"权威站白名单 + 新闻性表述软化"的设计。
- 单一域名占榜告警：bing 整页被单一 SEO 农场占据的可复现案例，催生按引擎分组的检测。

## v3.2 · 收尾与打磨（2026-09-29）

- `--days` 原生时间过滤（新发现：智谱 recency 模式服务端不回 URL → url_missing 方案）。
- sqlite 查询缓存（TTL 6h）、API 端点全参数化、引擎特性对比文档、README 重构。
- **MIT 定案**；发布前自查脚本 `security_check.py`（诱饵实测可抓）。
- **做减法与定版**：搜狗自家双通道移除（网页版+识图，长期不可用；起源章说的
  "搜狗引擎"是智谱 API 里的搜狗索引档，不受影响）、博查评估后不引、
  百炼旧 skill 退役备份——引擎池定格 **9 引擎（默认池 7 + 按需 2）**，
  "高频才进池"成为选型铁律。
- AMiner 学术搜索本来也想引入，最终以"用处不大"放弃——
  与起源章里那句"最后放弃了"是同一个决定。

## 开源（2026-09-30）

独立仓库首发，MIT。

## v3.3.x · 第一位真实用户（2026-10）

开源带来了它最想要的东西：**真实的使用者**。一位在 DeepSeek Harness 上使用的用户
做了一轮很专业的实测，提交了一份逐条取证的缺陷报告，这个工具箱因此经历了
第一次"来自用户的"修复批次（v3.3.1）：

- **frontmatter 出过一次静默事故**：description 的块标量正文顶格（少了两格缩进）
  = 非法 YAML——宽松解析器放行，严格解析器直接丢弃整条 skill 且无任何报错。
  教训写进了 `references/troubleshooting.md`：**验证工具和消费方不是同一个解析器时，
  "我这儿过了"不构成修复证据**。修复：补缩进 + 发布前 YAML 闸门
  （`check_docs.py` 现在会机械拦下这类问题），并把中文触发词前置
  （部分平台会话目录有 500 字符截断，截掉的恰好是触发词）。
- **缓存与日志搬了家**：默认从技能安装目录改到用户级数据目录
  （`%LOCALAPPDATA%` / `~/.cache`）——多工作区共用同一个技能根时不再互相污染，
  升级重装也不丢。这个改动来自使用者的真实场景。
- 一批"让别人拿去用更省心"的卫生工作：行尾统一 LF（`.gitattributes`）、
  `config.json` 模板化（仓库只收 `config.example.json`）、
  `secrets.json` 支持 `"env:变量名"` 指针（随目录迁移但不落明文）。

被真实使用是最好的打磨。

## v3.4.0 · 真实机器上的打磨（2026-11-22）

第二位使用者的实测反馈，带来一次更贴近日常使用的打磨：

- **引擎会抽风，工具要会换**：Bing 对个别中文长查询会整页返回单字词条
  （"无尽的拉格朗日 永恒风暴 舰船"→全是"无"）。现在整轮 0 条相关时，
  自动换免 key 引擎重搜一次，并留下 `relevance_rescue` 审计字段；
  要不要动付费引擎由配置显式决定，不悄悄花钱。
- **控制台不再崩**：中文站把图标塞进私用区字符，GBK 控制台一 print 就退出；
  stdout/stderr 统一 UTF-8，入库前清掉这些字符。
- **`--out`**：JSON 直写 UTF-8 无 BOM，绕开 PowerShell 管道的编码坑。
- **正文提取学会"看主体"**：不再按文本最长选到全站导航；bwiki 词条页
  前 60 行"编辑帮助/最近更改"的问题修复，另加 `--body-only`。
- **百度验证页不再伪装成零结果**：识别后明确报"IP 限流"，`site:` 查询尤其
  容易触发——这类限制如实写进文档，不假装工具能突破。

版本号从 v3.3.1 走到 v3.4.0：不是功能长胖，是让它在真实机器、真实终端、
真实站点上少摔几跤。

## v3.5.0 · 成本与可观测（2026-11-28）

看了 `dsh-grok-search` 的工程做法，借了三条约束，没有借它的 Rust/UI 重插件路线：

- **免费额度引擎扩到三家**：Firecrawl（免 key，1000 credits/月≈500 次搜索）、
  Exa（$10/月≈2500 次 Lite）、TinyFish（12000 次/天、30 次/分）。Tavily 仍是
  1000 credits/月；Grok/xAI API 没有可依赖的免费档，没有引入。
- **一条查询一条链路**：`route` 记录每个引擎的 ok/empty/error/skipped/abandoned、
  耗时、结果数、最终贡献；`served_by` 回答"谁真正服务了这次查询"
  （`engine_used` 只是"尝试过且返回过结果"）。
- **成本护栏**：空结果救援与零相关救援默认只走免 key 引擎；付费引擎必须显式
  配置 `rescue.engines` / `allow_paid`，不静默花钱。
- **逐源体检与本地用量**：`check_engines.py` 把 missing_key / empty / error 分开报；
  `usage.py` 只做本地计数，并明确写"本地计数≠服务商余额"。
- **CI**：GitHub Actions 跑 frontmatter 闸门、文档一致性、密钥扫描、全脚本编译。

顺带修了 Bing 的单引擎预算：预热与搜索原先各给一份 timeout，最坏能把一个引擎
拖到 30 秒；现在共用一份预算。

## v3.6.0 · 多 Agent 可追溯（2026-11-28）

按《Agent Skill 开发与设计研究报告》复盘后，把"多 Agent 可追溯"补齐，但不引入异步日志/外部 tracing：

- **调用方上下文**：`search.py` / `deep_search.py` 新增 `--trace-id`、`--task-id`、`--actor`、
  `--attempt`、`--parent-run-id`，并支持 `AWS_*` 环境变量；缺省 `trace_id=run_id`、
  `actor=unknown`、`attempt=1`。上下文只做归属标识，不参与搜索逻辑。
- **日志 schema v2**：新增 `trace_id/task_id/actor/attempt/parent_run_id/ts_iso/version/
  warning/origin_run_id`；写入改为单行 `os.write + O_APPEND`，多进程并发不再用
  `TextIOWrapper` 多次写。
- **deep_search 可追踪**：顶层生成 run_id/trace_id，节点搜索把 `trace` 传给
  `fetch_all_fused`；写一条 `kind=deep_search` 记录，`nodes` 给节点摘要、`route` 给节点级链路。
- **P1**：`--fail-on-empty` 让 `total=0` 退出 3；SQLite 缓存启用 WAL + `busy_timeout`，
  降低多 Agent 并发写锁冲突。
- **规范修正**：按报告"技能目录不要放 README.md"，安装副本同步时移除 README；
  仓库根保留 README 供 GitHub 使用。`check_docs.py` 增加 `name == 父目录名` 校验。

**仍未做**：SKILL.md 正文约 9.3k tokens（cl100k），高于报告建议的 5k 预算；需要单独一轮把
config 样例/故障表拆到 `references/`，本轮不与 P0/P1 混做。

## v3.7.0 · 规范合规 + 触发评测（2026-11-28）

按《Agent Skill 开发与设计研究报告》做"规范合规 + 触发评测"，不改搜索行为：

- **SKILL.md 瘦身**：9.3k → 4.5k tokens（cl100k）。config 样例/依赖/密钥迁入
  `references/config.md`；失败表并入 `references/troubleshooting.md`；B 站/三模态/
  embedding 细节迁入 `references/adapters.md`。SKILL.md 只留入口与判据。
- **L1 触发评测**：20 条正/负/边界样本在 `evals/trigger_cases.json`；
  `scripts/eval_trigger.py` 负责样本校验、跑法清单与 TP/FN/FP/TN 记分；
  `references/evals.md` 写清跑法、判定标准与八层覆盖。触发是模型行为，脚本不代跑。
- **L0 闸门扩展**：`check_docs.py` 增加 SKILL.md token 预算（<5,000）、本地引用可达、
  evals schema 校验；config 样例改从 `references/config.md` 读取；CI 加 tiktoken 与
  `eval_trigger.py --json`。
- **安装副本**：按规范移除 README 与 TROUBLESHOOTING，技能目录只留 SKILL.md +
  scripts + references + evals。

**没做**：L2/L4-L7 的完整评测体系；L1 的实际模型跑分（需要 Agent 会话，不能由脚本代跑）。

## v3.7.1 · 反爬墙识别与请求礼貌化（2026-11-30）

反爬墙专项审查后的"简单部分"，目标是**少撞墙、撞墙后能识别并降级**，不做验证码破解/指纹伪造：

- `_get` 只对超时/连接错误/5xx/429 重试；403/404/401 直接报错；429 尊重 `Retry-After`（上限 10s），重试带抖动。
- Bing / DuckDuckGo 挑战页（Just a moment、unusual traffic、人机验证、anomaly）识别为 `error`，不再当成"零结果"。
- `read_page` 四层都识别挑战页；识别到就继续降级，不把挑战页正文当结果。
- B 站 `-352/-412` 单独抛 `BiliRiskError`，提示冷却 5-10 分钟；`-404` 不再触发 Playwright 兜底。
- 图搜图上传前校验文件（存在、非空、≤10MB、magic bytes）；图片/视频下载带来源页 Referer。
- **没做**：主机级共享冷却/熔断、`blocked` 一等状态、`trust_env=False` 代理分流——这些是结构改造，留到 3.8。

## v3.7.2 · LLM 依赖清零（2026-11-30）

架构减法：**skill 不再持有任何 LLM key、不再直接调用大模型**，需 LLM 的环节全部交给 harness（调用方 Agent）。

- 移除 `deep_search.py`（Planner/Writer/节点结论）与 `embed_results.py`（embedding + rerank），
  旧代码归档到本地 `dev/legacy/`，仓库中删除；`search.py` 同步去掉 `--rerank` / `--embed`。
- `ocr_image.py` 去掉视觉大模型 `vl` 通道，只保留 easyocr（默认）/ tesseract 两路本地 OCR；
  手写体/公式/复杂排版由 harness 直接看图完成。
- `common.py` 删除 `DMXAPI_DEFAULT`、`dmxapi_key()`、`.zcode` 凭证兜底与相关说明；
  `config.json` / `config.example.json` / `references/config.md` 清除 `dmxapi`、`deep_search`、
  `embed`、`rerank`、`ocr.vl_model` 段；`check_docs.py` 白名单同步缩减。
- 文档口径统一为"skill 出确定性工具（检索/读页/本地 OCR/B 站数据），LLM 编排与写作由 harness 负责"；
  触发样本 pos-008（深度调研）改判为 `search.py+read_page.py`。

理由：编排层需要模型选择、上下文管理、预算与重试，这些本来就在 harness 手里；skill 再持一份 key
只会造成凭证分散、行为与模型版本耦合。减法之后 skill 的边界清晰：给一次调用一个确定结果。

## v3.7.3 · 装得上，读得懂（2026-12-01）

开源两个月，0 star。复盘下来不是功能不够，是两件事：**装不上**——要 clone、pip、再自己找技能目录；
**读不懂**——README 在讲作者视角的故事，没回答陌生人那句"这解决我什么麻烦"。

- `install.ps1` / `install.sh`：扫本机已有的 agent，装进每一处真实存在的目录，
  不给没装的软件凭空建目录；`-DryRun` 可以先看会动哪儿。这台机器上一次装成 8 个、跳过 7 个。
- `README.en.md`：英文版独立重写；`releases/` 改成 changelog 体例；`HISTORY.md` 加了时间线表。
- `ROADMAP.md` 移出仓库——版本规划是内部节奏，不该占对外文档的位置。
- 修了 `ocr_image.py` 一个默认即崩的 bug：`--lang` 的默认值 `ch_sim,en` 是 easyocr 的命名，
  直接拼给 tesseract 会去找一个不存在的语言文件。**默认参数下这条通道从来没工作过。**

顺便记一笔环境：tesseract 的语言包放用户目录、用 `TESSDATA_PREFIX` 指过去，
比写 `Program Files` 少一次提权。

---

回头看，这个工具箱走了一条"合流"的路：小龙虾上的那个 local 搜索（名字从第一天起
就叫 advanced-web-search），和后来用 API 的那支百炼搜索，最终并成了同一个项目；
OpenClaw 时期的过滤法则与 embedding/rerank 理念，在每一代重写里都还看得见影子。

完整的私有开发日志不随仓库公开；这里写下的，是工具自己的故事。
从"跑不通的旧脚本"到多引擎工具箱，它的每一次失败都被写进了文档——
如果要说这个工具最大的功能是什么，其实是**诚实**：查得到就给来源，
查不到就明说，坏了告诉你为什么。
