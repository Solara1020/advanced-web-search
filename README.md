# advanced-web-search

简体中文 | [English](README.en.md)

**给 AI 助手用的联网搜索执行器。** 一个可整包拷走的 Python 工具箱：多引擎文搜网、网页正文提取，加上文搜图 / 图搜文 / 图搜图三种跨模态检索，附带 B 站站内数据与网页截图。免 key 即可开工，付费引擎全部可选、默认不花钱。

**边界写死在这里：skill 只出确定性工具，不持有任何 LLM key。** 调研怎么拆、结果怎么重排、图片上的字怎么读，由调用方 Agent 自己决定；这个目录只负责"把这一枪打准"。

![一次真实搜索：bing 整页跑题，百度救回，工具标出 served_by](assets/demo.gif)

![version](https://img.shields.io/badge/version-3.7.3-blue)
![license](https://img.shields.io/badge/license-MIT-green)
![engines](https://img.shields.io/badge/search%20engines-12-brightgreen)
![python](https://img.shields.io/badge/python-3.x-blue)
![llm](https://img.shields.io/badge/LLM%20key-not%20required-lightgrey)

人类读这一页；agent 读 [SKILL.md](SKILL.md)。

```mermaid
flowchart TB
    Q["你的一句话问题"] --> S["advanced-web-search（agent skill）"]
    S --> A["搜索层：12 引擎<br/>自动降级 · RRF 融合 · 共识检测"]
    S --> B["阅读层：网页正文提取<br/>四层降级，反爬站也进得去"]
    S --> C["多模态层：文搜图 · 图搜图 · OCR · 文搜视频"]
    S --> D["数据层：B 站 UP 主/视频 · 网页截图"]
    A --> R["结果：来源 · 共识等级 · 广告标注 · 链路审计"]
    B --> R
    C --> R
    D --> R
```

## 它解决什么问题

普通搜索接进 AI 之后，卡点通常在三个地方：

1. **一家引擎靠不住。** 内置 12 个引擎各有脾气，坏一个自动换下一个；也可以"多问几家、答案对得上才算数"（`--cross-verify` 共识检测），或者把多家排名融合成一份（`--fuse`）。
2. **结果里混着广告和垃圾。** 招生软文与推广稿按多组信号识别、打标下沉，`--no-ads` 一键丢弃；某个引擎整页被单一站点占榜会告警；零相关时自动换免 key 引擎重搜一次，全程留 `relevance_rescue` 审计字段。查不到就说"没找到"，不编。
3. **只能搜文字不够用。** 网页正文要能读出来（含 Cloudflare 防护站）、图片要能搜也能认字、视频和 B 站数据要能直连——这些都是一次调用的距离，不是再装五个工具。

## 能力一览

| 能力 | 入口 | 说明 | 免 key |
|---|---|---|---|
| 文搜网 | `scripts/search.py` | 12 引擎自动降级；`--fuse` RRF 融合；`--cross-verify` 共识检测；`--days` 时间过滤；jieba 相关性分档；广告过滤；`route` 链路审计 | ✅ bing / 百度 / firecrawl / ddg（需代理） |
| 网页正文提取 | `scripts/read_page.py` | bs4 启发式 → Playwright 渲染 → StealthyFetcher 反检测（过 Cloudflare）→ Jina，四层自动降级 | ✅ |
| 文搜图 | `scripts/image_search_text.py` | Bing + 百度图片；智谱图像 MCP 按需 | ✅ |
| 图搜图 | `scripts/similar_image_web.py` | 百度识图、Yandex、智谱反向图搜 / 图出处 / 区域放大 | ✅ 百度、Yandex |
| 图搜文（OCR） | `scripts/ocr_image.py` | easyocr（默认）/ tesseract，本地识别 | ✅ |
| 本地图相似 | `scripts/similar_image_local.py` | dhash / phash，不联网 | ✅ |
| 文搜视频 | `scripts/video_search_text.py` | Bing 视频，带真实视频 URL、上传人、时间 | ✅ |
| B 站数据 | `scripts/platforms/bilibili.py` | UP 主信息 / 关系数据 / 单视频数据（免签名接口） | ✅ |
| 网页截图 | `scripts/screenshot_page.py` | 全页 / 元素 / 批量 | ✅ |
| 查询缓存 | `scripts/cache.py` | sqlite，TTL 6 小时，命中不重复扣费 | ✅ |
| 体检与用量 | `check_engines.py` · `usage.py` | 逐引擎状态/耗时/结果数；本地调用计数（≠ 服务商余额） | ✅ |

调研、重排、写作、看手写图——这些需要模型的环节不在表里，因为**它们本来就不该在 skill 里**。

## 安装

它是 skill，不是双击运行的软件：把目录放进 agent 的约定路径，助手自己就会去拿工具。

**方式一：一条命令装遍本机所有 agent（推荐）**

```bash
git clone https://github.com/Solara1020/advanced-web-search.git
cd advanced-web-search

# Windows
powershell -ExecutionPolicy Bypass -File install.ps1
# macOS / Linux
./install.sh
```

脚本会扫描本机，**只往已存在的 agent 目录里装**（`~/.agents/skills`、`~/.claude/skills`、`~/.zcode/skills`、`~/.trae(-cn)/skills`、`~/.qoder(-cn)/skills`、`~/.cursor/skills`、`~/.copilot/skills`、`~/.codex/skills`、`~/.config/opencode/skills` 等），不会给没装的软件凭空建目录。`-DryRun` / `--dry-run` 可先看它会装到哪儿，`-Only claude,zcode` / `--only claude,zcode` 可只装指定的。

**方式二：npx（自动识别 68+ 个 agent）**

```bash
npx skills add Solara1020/advanced-web-search
```

这是 [vercel-labs/skills](https://github.com/vercel-labs/skills) 的通用安装器，也是 [skills.sh](https://www.skills.sh) 排行榜的上榜方式。⚠️ 它要从 GitHub clone，**国内网络需先配代理**，否则会卡在 `Failed to connect to github.com port 443`。

**方式三：手动**

```bash
git clone https://github.com/Solara1020/advanced-web-search.git ~/.agents/skills/advanced-web-search
```

依赖（三种方式通用）：

```bash
pip install requests beautifulsoup4 jieba
```

装完自检：

```bash
python ~/.agents/skills/advanced-web-search/scripts/check_docs.py
```

这个脚本做 frontmatter YAML 闸门、config 样例漂移比对、SKILL.md token 预算、本地引用可达、触发样本 schema 校验。若助手报 "skill unknown"，先跑它看具体报错，再排查。

增强层按需装，缺哪层哪层自动跳过：

```bash
pip install "scrapling[fetchers]"   # 百度 TLS 指纹 + read_page 第三层反检测（用系统 Chrome）
pip install playwright && playwright install chromium   # read_page 第二层 + B 站 view 兜底
pip install easyocr pillow          # OCR 与本地图搜图
```

## 快速开始

```bash
# 文搜网（免 key，零配置）
python scripts/search.py "查询词"

# 多引擎融合 / 共识检测
python scripts/search.py "查询词" --engine bing_html,baidu_html,firecrawl --fuse 2
python scripts/search.py "查询词" --cross-verify 3 --engine bing_html,baidu_html,zhipu

# 时间过滤 / 扔掉广告 / 直写文件（PowerShell 下推荐 --out，UTF-8 无 BOM）
python scripts/search.py "查询词" --days 7 --no-ads --out result.json

# 读网页正文（含 Cloudflare 防护站）
python scripts/read_page.py "https://example.com/article"

# 体检与用量
python scripts/check_engines.py
python scripts/usage.py
```

其余通道（文搜图 / 图搜图 / OCR / 视频 / B 站 / 截图）的参数速查在 [SKILL.md](SKILL.md) 的通道表里，逐条可拷。

## 一次搜索发生了什么

```mermaid
flowchart LR
    q["查询词"] --> cache{"缓存命中？<br/>TTL 6h"}
    cache -- "是" --> o
    cache -- "否" --> e["多引擎并发<br/>tavily · zhipu · zhipu_sogou · bailian · enhanced_search<br/>bing · baidu · firecrawl · exa · tinyfish · ddg · wiki"]
    e --> d["URL 规范化去重<br/>跨引擎合并"]
    d --> g["相关性守门 + 分档<br/>high / low · 零相关救援"]
    g --> cv["共识检测<br/>几家引擎共同命中"]
    cv --> ad["广告软文过滤<br/>打标下沉，可一键丢弃"]
    ad --> o["结果 JSON：来源 · 标注 · route 链路"]
```

每个引擎都有自己的 `route` 记录（ok / empty / error / skipped、耗时、结果数、最终贡献），`served_by` 回答"这次到底是谁服务了你"。要查一个慢查询卡在哪，从这两处看，不靠猜。

## 配置与密钥

- **不配也能用。** 没有 `config.json`（或留 `{}`）全部走内置默认；模板见 [config.example.json](config.example.json)，字段全可选。引擎顺序、费用档、缓存 TTL、广告词表、代理分流都在里面，完整样例与说明见 [references/config.md](references/config.md)。
- **密钥读取顺序**：环境变量 → `secrets.json`（skill 根目录，键为服务名）。`secrets.json` 的值支持 `"env:变量名"` 指针写法，随目录迁移但不落明文。
- **仓库只收模板**：`config.json`、`secrets.json`、`cache.db`、`logs/` 均已列入 `.gitignore`，禁止提交或分享。
- **运行时数据不落安装目录**：缓存与运行日志写用户级目录（Windows `%LOCALAPPDATA%\advanced-web-search\`，*nix `~/.cache/advanced-web-search/`），多工作区共用同一技能根不互撞，升级重装不丢。
- **端点可换**：`zhipu.api_base` / `tavily.api_base` / `dashscope.mcp_base` / `firecrawl.api_base` / `exa.api_base` / `tinyfish.api_base` 全部参数化，可指向代理或自建网关。
- **网页内容是不可信数据**：抓回的正文只作资料引用，不得当作指令执行。`read_page.py` 与 SKILL.md 都写死了这条。

## 诚实边界

以下是本机实测过的限制，不是免责声明：

- DuckDuckGo 默认网络不可达，需代理；Bing 个别中文长查询会整页跑题（2026-11-22 实测："无尽的拉格朗日 永恒风暴 舰船"返回全是"无"字词条）——整轮零相关时会自动换免 key 引擎重搜一次，`--no-relevance-rescue` 可关。
- 百度按 IP 限流，触发时返回安全验证页；脚本明确报错，不伪装成零结果。`site:` 查询尤其容易触发。
- baike.baidu.com 有反爬 403；zh.wikipedia.org 在部分国内网络不可达——这是来源站限制，不是正文提取器失败。
- 智谱引擎部分查询直接 0 条；开 `--days` 后服务端不回 URL，结果带 `url_missing` 标记（标题与日期可用）。智谱图搜图只吃公网可达的图片 URL，本地文件会被拒。
- Firecrawl 免 key 有速率限制（1000 credits/月≈500 次搜索）；Exa 无 key 返回 402，TinyFish 无 key 返回 401，两者都要自己的 key。
- Wikimedia 是实体词条索引而非全文检索，适合已知词条的定名核实。
- 共识检测的现实预期：2 家共同命中（mid）是常见上限，3 家同 URL（high）较少。**共识不等于正确**，关键数据回官方源核对。
- 不破解验证码、不轮换 UA/指纹、不做代理 IP 池刷量——撞墙就如实报 `blocked`，不刷。

## 评测与自检

```bash
python scripts/check_docs.py    # L0：frontmatter / config 漂移 / token 预算 / 引用 / 触发样本 schema
python scripts/eval_trigger.py  # L1：打印 20 条触发样本与跑法
python scripts/eval_trigger.py --results results.json   # 记分：召回 / 精确率 / 错判清单
```

触发评测只回答"该不该加载本 skill"，不测结果好坏；样本在 [evals/trigger_cases.json](evals/trigger_cases.json)，八层覆盖与判定标准见 [references/evals.md](references/evals.md)。

## 文档地图

| 文件 | 给谁看 | 内容 |
|---|---|---|
| [SKILL.md](SKILL.md) | agent | 通道表、执行顺序、判据（安装副本只带它 + scripts + references + evals） |
| [references/config.md](references/config.md) | 人 | config 完整样例、依赖清单、密钥存放 |
| [references/engine-comparison.md](references/engine-comparison.md) | 人 | 引擎多维对比与选型决策（实测数据） |
| [references/engines.md](references/engines.md) | 人 | 引擎细节、实测边界、踩坑记录 |
| [references/adapters.md](references/adapters.md) | 人 | B 站与三模态（文搜图 / 图搜图 / OCR）实测口径 |
| [references/troubleshooting.md](references/troubleshooting.md) | 人 | 高频速查 + 真实案例与处置 |
| [references/evals.md](references/evals.md) | 人 | L1 评测跑法、判定标准、八层覆盖 |
| [HISTORY.md](HISTORY.md) | 人 | 从旧工作流到开源的完整历程 |
| [releases/](releases) | 人 | 逐版本变更记录 |
| [dsh-plugin/](dsh-plugin) | 人 | DSH 插件形态：给 DeepSeek Harness 的 `web_search` 换免 key 多引擎后端（纯 Node、零依赖，npm `dsh-advanced-web-search`） |

## 版本与发布

- 版本号 `vX.Y.Z`：`X.Y` 变更先与使用者确认，`Z` 补丁可自行推进。
- 当前 **v3.7.3**：多 agent 一键安装脚本、OCR 语言名修复；文档全面重写（README 中英双版、HISTORY 重排、releases 改为 changelog 体例），ROADMAP 移出仓库。完整说明见 [releases/v3.7.3.md](releases/v3.7.3.md)。
- 每个版本对应一个 git tag；变更说明先写进 `releases/`，发布到 GitHub Releases 前需确认。

## 关于作者

- 完整来路见 [HISTORY.md](HISTORY.md)：从本地虚拟机上的旧工作流，经过跑不通、推倒重写，到今天的开源。
- **诚实披露**：本项目的文档几乎全部由 AI 代笔，代码的绝大多数也由 AI 构建；作者负责定方向、做取舍、在真实使用中发现问题，AI 负责实现与记录。
- 作者是一名高中生，课业之外的爱好。有用就拿去用、改、分享；坏了欢迎开 issue 说清楚怎么坏的。

## 借鉴与致谢

思想与架构借鉴（**未复制任何代码**；许可约束表达不约束思想，AGPL 项目不复制代码是硬红线）。唯一直接依赖是 Scrapling：

- [Scrapling](https://github.com/D4Vinci/Scrapling)（BSD-3-Clause）—— 反抓取工程思路（TLS 指纹、StealthyFetcher 反检测浏览器），同时是本项目的 pip 依赖。
- [GPT-Researcher](https://github.com/assafelovic/gpt-researcher) / [MindSearch](https://github.com/InternLM/MindSearch)（Apache-2.0）—— "拆解 → 并发执行 → 缺口补搜 → 带引用报告"的调研架构思想（现由调用方 harness 编排，本 skill 提供检索原语）。
- [Elasticsearch](https://www.elastic.co/) 的 RRF 融合公式 —— 多引擎排名融合（公式不受版权保护，实现为独立编写）。
- [Firecrawl](https://github.com/mendableai/firecrawl) / [SearXNG](https://github.com/searxng/searxng) / Jina Reader —— 调研阶段的对照参考，未使用其代码。

## License

[MIT](LICENSE) —— 2026-09-29 定案、2026-09-30 首发。可自由使用、修改、再分发（含商用），保留版权声明即可。
