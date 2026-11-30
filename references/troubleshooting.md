# TROUBLESHOOTING — 常见失败与完整问题库

> 高频问题先看上面的速查表；需要真实案例、查证过程与历史处置时看下面的完整账本。
> 规则：每遇到一个新问题追加一条；不删旧条目，过时的标 `[已失效]`。

## 一、高频速查

| 现象 | 处理 |
|---|---|
| 403/反爬页 | read_page 自动降级到 StealthyFetcher 层（系统 Chrome 反检测，治 Cloudflare 类，慢 15-30s）；仍失败 → 等 30-60 秒重试；换引擎 |
| Bing 零结果 | 自动降级 DDG；仍无 → 换更通用查询词，先简后繁 |
| `relevant_count=0` / warning 出现 | 查询词与结果全部不相关——已默认自动换免 key 引擎重搜一次（看 `relevance_rescue` 字段）；仍为 0 就换词或 `--fuse` 多引擎，**别硬编结论** |
| Bing 中文长查询整页离题（如「无尽的拉格朗日 永恒风暴 舰船」全返回「无」字词条） | Bing 收到完整查询但自身返回了单字结果（2026-11-22 实测）；零相关自动换引擎已兜底，仍不行就换 `baidu_html`/`zhipu`，或拆词/加引号 |
| Windows 控制台 `UnicodeEncodeError: 'gbk' codec` | 结果含私用区字符（U+E000–U+F8FF，中文站图标字体）。已修：stdio 统一 UTF-8 + 入库前清洗；旧版可临时 `$env:PYTHONIOENCODING="utf-8"` |
| PowerShell 重定向的 JSON 读不了（`Expecting value: line 1 column 1`） | PowerShell 管道默认 BOM/UTF-16。改用 `--out 结果.json`（脚本直写 UTF-8 无 BOM + LF），别走管道 |
| 百度报「百度安全验证（IP 限流）」 | 百度按 IP 限流；`site:` 查询尤其易触发（精确短语 `"..."` 实测可用）。换 bing/zhipu/tavily，或等 30–60 分钟 |
| baike.baidu.com 403 / zh.wikipedia.org 连接重置 | 站点反爬或本机网络被墙，不是提取器故障。百科改用搜索摘要/其他源；维基需代理 |
| read_page 正文前几十行全是导航 | 已改为正文容器优先 + 噪声容器剔除；个别站仍有残留时加 `--body-only` |
| Firecrawl 返回 402/429 | 免 key 通道按 IP 限流；402=额度用完，429=请求过密。加 `secrets.json["firecrawl"]` 提高额度，或换引擎；`check_engines.py --engine firecrawl` 可确认 |
| Exa 返回 402 `X402_PAYMENT_REQUIRED` | 没配 key 或额度耗尽。免费 $10/月需登录 Exa 控制台拿 `EXA_API_KEY`；配好后 `--engine exa` |
| TinyFish 返回 401 `MISSING_API_KEY` / 连接重置 | 需 `TINYFISH_API_KEY`；本机直连不稳时把 `tinyfish` 加进 `vpn_engines`（走 `proxy_vpn`） |
| B 站 view 返回 412/风控 | 脚本自动 Playwright 兜底；仍失败 → 间隔几分钟再试（风控冷却） |
| 图搜图联网不可用 | 走降级链（OCR→文搜图 / pHash），不报错阻塞任务 |
| OCR 空输出 | 查清晰度/旋转/字号；长图切块；换 `--via tesseract` |
| 智谱图搜图报 `Invalid image URL` | 该通道只吃**公网可达的图片 URL**：本地文件/data:URI 被服务端拒；被墙站点图源 HEAD 超时（10s）也被拒。本地图改用 `baidu_image`，或先传图床拿 URL |
| 智谱 MCP 返回中文乱码（mæºæ…） | 已修（`r.content.decode("utf-8")`）；如再出现说明又用了 `r.text`（requests 默认按 ISO-8859-1 解未声明 charset 的响应） |
| 智谱 MCP 报 `IncompleteRead`/分块截断 | 大响应偶发，`mcp_broker_call` 内置重试；仍失败重跑一次即可 |
| wiki 查询零结果 | 它是**实体词条索引不是全文检索**（「赋分制」「2026分数线」这类查不到词条）——换通用引擎，别当引擎故障 |
| `quality_notes` 报某引擎被单一域名占榜 | 该引擎本次排序被 SEO 农场污染（bing 实测），别采信其结论；换查询说法（拆词加空格常有效）或换引擎复核 |
| `--days` 结果全带 `url_missing` | 智谱 recency 模式服务端不回 link（裸测定位，2026-09-29）——标题/日期可用，拿标题回搜溯源；或换 tavily `--days` |
| 缓存返回了旧结果 | 输出 `cache.hit=true` 带 `age_minutes`；时效敏感查询加 `--no-cache`，或调小 `config.cache.ttl_hours` |
| config.json 改了没生效 | 确认在 skill 根目录（与 SKILL.md 同级）、JSON 无尾逗号；CLI 参数优先于 config |

## 一·五、反爬墙处理（2026-11-30）

- `_get` 只对超时/连接错误/5xx/429 重试；403/404/401 直接报错，不再盲目重试。429 尊重 `Retry-After`（上限 10s），重试带抖动。
- Bing / DuckDuckGo 返回的“Just a moment / unusual traffic / 人机验证 / anomaly”挑战页会被识别为 `error`，不再伪装成“零结果”。
- `read_page` 四层（bs4 → playwright → stealthy → jina）都会识别挑战页；识别到就继续降级，不把挑战页正文当结果。
- B 站 `-352/-412` 单独抛 `BiliRiskError`，提示冷却 5-10 分钟；`-404` 不再触发 Playwright 兜底，避免重复撞墙。
- 图搜图上传前校验本地文件（存在、非空、≤10MB、jpg/png/webp/gif magic bytes）；图片/视频下载带来源页 Referer。
- **不做**：自动打码/过滑块、轮换 UA/指纹池、代理 IP 池刷量——这些是过度对抗，稳定性差且违背“降级而非破解”的原则。

## 二、完整问题库

| 日期 | 现象 | 根因（查证结果） | 处置 | 状态 |
|---|---|---|---|---|
| 2026-09-13 | 搜狗网页搜索/识图全部失败 | 常态滑块验证码无法自动化；识图上传入口下线 | 两通道整体移除（v3.2.1） | [已终结] |
| 2026-09-23 | 智谱引擎个别查询直接 0 条（报名类查询实测 5/5） | 服务端行为（link 全空条目被过滤），非本地问题 | 换措辞/换引擎，自动降级已兜底 | 观察中 |
| 2026-09-23 | 智谱「知乎覆盖」宣传未兑现 | 3 种域名格式 × 2 种 intent 多次查询全 0 条；对照组证明过滤机制正常 | 如实记录，不替厂商圆场；该档按需使用 | [已定论] |
| 2026-09-27 | bing 对「重庆高考报名时间」整页返回同一农场站（ditu.me） | 引擎侧排序被 SEO 农场污染（可复现）；拆词加空格即恢复 | quality_notes 占榜告警保留兜底；根治见 2026-10-01 | [已修复] |
| 2026-09-29 | 智谱 `--days` 过滤后全部条目没有 URL | 裸调 API 定位：开启 `search_recency_filter` 后服务端系统性不回 `link` | 返回 `url_missing: true` 的无链条目（标题/日期可用） | 当前方案 |
| 2026-09-29 | 图搜图报 `Invalid image URL` | 智谱图搜图只吃**公网可达的图片 URL**：本地文件/data:URI 被拒；被墙图源 HEAD 超时被拒 | 本地文件自动跳过并落百度识图；文档如实标注 | [已定论] |
| 2026-09-30 | 技能加载报错 `description 超过 1024 字符` | v3.1/v3.2 扩写 description 时没量长度（实测 1243，超 219） | 重写为 841 字符；改 description 后必须量长度（≤1000） | [已终结] |
| 2026-10-01 | bing 对「重庆 高考冲刺班 提分」整页 10/10 返回华为官网（离题诱饵页） | A/B 实测：不预热 cookie 时会触发；预热+form=QBRE 后恢复正常 | engines.bing_html 恒定预热（线程内 session 复用，预热失败自动退化旧行为） | [已修复] |
| 2026-10-01 | wiki 引擎查「赋分制」零结果、「Newton」返回「曼联」 | 它是实体词条索引，非全文检索（设计边界） | 只用于已知词条名的定名核实；开放式检索走通用引擎 | [设计边界] |
| 2026-10-14 | 某平台上整条 skill 加载失败/静默消失，报错只说 unknown | frontmatter 的 description 块标量正文顶格未缩进 = 非法 YAML；宽松解析器能过，消费方严格解析器直接丢弃 | 修缩进；新增发布前 YAML 闸门（`scripts/check_docs.py` 的 `verify_frontmatter`）；description 触发词前置 | [已修复] |
| 2026-10-14 | 跨平台行尾不一致（本机 CRLF / 仓库 LF）成为排障干扰项 | 编辑器/工具链混用；行尾差异让「文件同名不同内容」 | 统一 LF：`.gitattributes`（`* text=auto eol=lf`）；CHECK_DOCS 含 CRLF 检测 | [已消除] |
| 2026-11-22 | Bing 对中文长查询「无尽的拉格朗日 永恒风暴 舰船」整页 10 条全是「无」字词条 | 裸抓 Bing 页面核实：搜索框回填完整查询，Bing 自身返回单字结果；同查询 baidu_html 正常 | 新增零相关自动换引擎；`--no-relevance-rescue` 可关 | [已修复] |
| 2026-11-22 | Windows 控制台 `UnicodeEncodeError: 'gbk' codec`，进程直接退出 | 中文站把图标字体编码进私用区（U+E000–U+F8FF），GBK 无法表示 | `common.setup_stdio()` 把 stdout/stderr 改 UTF-8；入库前 `sanitize_text()` 清洗 | [已修复] |
| 2026-11-22 | PowerShell 管道写出 JSON 后 `json.load` 报 `Expecting value: line 1 column 1` | PowerShell 管道默认 BOM/UTF-16 | 新增 `--out <path>`：脚本直写 UTF-8 无 BOM + LF | [已修复] |
| 2026-11-22 | 百度 `site:movie.douban.com` 返回无关结果 | 裸调核实：`site:` 触发百度安全验证（302 到 seccaptcha），HTTP 仍 200，旧代码误报零结果；精确短语正常 | `baidu_html` 识别验证页并抛明确错误；`site:` 改用 Bing/Tavily/智谱 | [当前方案] |
| 2026-11-22 | read_page 抓 bwiki 词条页，前 60+ 行全是导航 | 正文容器按「文本最长」选，选中含全站导航的 `#content`/`body` | 正文容器优先级 + 噪声容器剔除 + 标题去重；新增 `--body-only` | [已修复] |
| 2026-11-22 | baike.baidu.com 全通道 403；zh.wikipedia.org 连接重置/超时 | 百科反爬 403；维基本机网络层不可达（10054/超时），四层提取器救不了网络 | 如实标注：百科改用搜索摘要/其他源；维基需代理 | [环境限制] |
| 2026-11-28 | Bing 单引擎偶尔要 20-30 秒才返回 | 拆分测量：预热走 `www.bing.com` 实测 17-18s，真正搜索 0.2s | 预热改 `cn.bing.com` 且最多等 4s；所有引擎加单引擎硬上限 timeout+1s；实测 6.7s | [已修复] |
| 2026-11-28 | Firecrawl 免 key 调用偶发 402/429 | 免 key 通道按 IP 限流；免费档 1000 credits/月（约 500 次搜索） | 配 `secrets.json["firecrawl"]`；`check_engines.py --engine firecrawl` 单独确认；不要放进高频自动池 | [当前方案] |
| 2026-11-28 | Exa 无 key 返回 402；TinyFish 无 key 返回 401 | 两家都需要 key；免费额度需在各自控制台注册 | key 放 `secrets.json` 的 `exa` / `tinyfish`；TinyFish 直连不稳时加进 `vpn_engines` | [当前方案] |

## 三、本机使用记录（各使用者自行扩充）

| 日期 | 现象 | 处置 |
|---|---|---|
| （示例）2026-10-01 | 本机未开梯子时 ddg_html 连接被重置 | 属预期（ddg 需梯子）；已由 vpn_engines 分流处理 |
| 2026-10-14 | 两个工作区共用 `~/.agents/skills` 同一个技能安装根 → cache.db / logs 互相污染 | v3.3.1 起默认改用户级数据目录（`%LOCALAPPDATA%\advanced-web-search\`） |

## 四、新增记录模板

```markdown
| YYYY-MM-DD | 什么现象（可复现步骤一句话） | 查到什么根因（怎么查的） | 怎么办的 | 当前方案/已终结/观察中/设计边界 |
```
