# TROUBLESHOOTING — 使用问题记录

> 这个文件记录**真实使用中遇到的问题与处置**，随使用持续扩充。
> 规则：①每遇到一个新问题，追加一行（用下面的模板）；②不删旧条目——已过时的标 `[已失效]`；
> ③各使用者可自行扩充，尤其是"本机使用记录"一节（不同习惯会遇到不同问题）。
> SKILL.md 的「常见失败与修复」只是高频速查，这里是完整账本。

## 一、通用问题库

| 日期 | 现象 | 根因（查证结果） | 处置 | 状态 |
|---|---|---|---|---|
| 2026-09-13 | 搜狗网页搜索/识图全部失败 | 常态滑块验证码无法自动化；识图上传入口下线 | 两通道整体移除（v3.2.1） | [已终结] |
| 2026-09-23 | 智谱引擎个别查询直接 0 条（报名类查询实测 5/5） | 服务端行为（link 全空条目被过滤），非本地问题 | 换措辞/换引擎，自动降级已兜底 | 观察中 |
| 2026-09-23 | 智谱"知乎覆盖"宣传未兑现 | 3 种域名格式 × 2 种 intent 多次查询全 0 条；对照组证明过滤机制正常 | 如实记录，不替厂商圆场；该档按需使用 | [已定论] |
| 2026-09-27 | bing 对"重庆高考报名时间"整页返回同一农场站（ditu.me） | 引擎侧排序被 SEO 农场污染（可复现）；拆词加空格即恢复 | quality_notes 占榜告警保留兜底；**根治见 2026-10-01** | [已修复] |
| 2026-09-29 | 智谱 `--days` 过滤后全部条目没有 URL | 裸调 API 定位：开启 `search_recency_filter` 后服务端系统性不回 `link` | 返回 `url_missing: true` 的无链条目（标题/日期可用） | 当前方案 |
| 2026-09-29 | 图搜图报 `Invalid image URL` | 智谱图搜图只吃**公网可达的图片 URL**：本地文件/data:URI 被拒；被墙图源 HEAD 超时被拒 | 本地文件自动跳过并落百度识图；文档如实标注 | [已定论] |
| 2026-09-30 | 技能加载报错 `description 超过 1024 字符` | v3.1/v3.2 扩写 description 时没量长度（实测 1243，超 219） | 重写为 841 字符；**改 description 后必须量长度（≤1000）** | [已终结] |
| 2026-10-01 | bing 对"重庆 高考冲刺班 提分"整页 10/10 返回华为官网（离题诱饵页） | A/B 实测（只测不改）：不预热 cookie 时会触发；**预热+form=QBRE 后恢复正常，正常查询无副作用** | engines.bing_html 恒定预热（线程内 session 复用，预热失败自动退化旧行为） | [已修复] |
| 2026-10-01 | wiki 引擎查"赋分制"零结果、"Newton"返回"曼联" | 它是实体词条索引，非全文检索（设计边界） | 只用于已知词条名的定名核实；开放式检索走通用引擎 | [设计边界] |
| 2026-10-14 | 某平台上整条 skill 加载失败/静默消失，报错只说 "unknown" | frontmatter 的 description 块标量正文**顶格未缩进** = 非法 YAML；**验证用的宽松解析器（PyYAML）能过，消费方的严格解析器（yaml.parse）直接丢弃且无逐条诊断**。教训：验证工具 ≠ 消费方时，"我这儿过了"不构成修复证据 | 修缩进；新增发布前 YAML 闸门（`scripts/check_docs.py` 的 `verify_frontmatter`，严格解析复核+块标量缩进检测）；description 触发词前置到前 500 字符内（部分平台会话目录有截断） | [已修复] |
| 2026-10-14 | 跨平台行尾不一致（本机 CRLF / 仓库 LF）成为排障干扰项 | 编辑器/工具链混用导致；行尾差异会让"文件同名不同内容"，干扰 diff 与排障 | 统一 LF：新增 `.gitattributes`（`* text=auto eol=lf`），CHECK_DOCS 闸门含 CRLF 检测 | [已消除] |
| 2026-11-22 | Bing 对中文长查询「无尽的拉格朗日 永恒风暴 舰船」整页 10 条全是「无」字词条（百度百科"无"、汉典、瓦罗兰特） | 裸抓 Bing 页面核实：搜索框回填的是完整查询，Bing 自身返回了单字结果（非本地 URL 编码/截断）；同查询 baidu_html 正常，首条即 bwiki 词条 | 新增**零相关自动换引擎**：整轮 `relevant_count=0` 时并发重搜 `relevance_rescue.engines`（默认免 key 的 bing/baidu/ddg），命中则替换并输出审计字段；`--no-relevance-rescue` 可关 | [已修复] |
| 2026-11-22 | Windows 控制台 `UnicodeEncodeError: 'gbk' codec can't encode character '\ue627'`，进程直接退出，一行结果没拿到 | 中文站把图标字体编码进私用区（U+E000–U+F8FF），GBK 无法表示；`print` 抛异常终止 | `common.setup_stdio()` 在 main 开头把 stdout/stderr 改成 UTF-8（errors=replace）；引擎结果入库前 `sanitize_text()` 清私用区与 BOM | [已修复] |
| 2026-11-22 | `python search.py ... \| Out-File -Encoding utf8 x.json` 后 `json.load` 报 `Expecting value: line 1 column 1` | PowerShell 管道写出 BOM/UTF-16（`utf8` 在 PS5 带 BOM）；不是 JSON 内容坏 | 新增 `--out <path>`：脚本自己写 UTF-8 无 BOM + LF，绕开管道编码；下游 `json.load` 直接可读 | [已修复] |
| 2026-11-22 | 百度 `site:movie.douban.com` 返回无关结果 | 裸调核实：`site:` 查询触发百度安全验证（302 到 seccaptcha/bioc-static），HTTP 仍是 200，旧代码误报"零结果"；精确短语 `"沙丘" 影评` 同机实测正常 | `baidu_html` 识别验证页并抛 `RuntimeError("百度安全验证（IP 限流）…")`，`skipped` 里可见；`site:` 改用 Bing/Tavily/智谱，或等限流解除 | [当前方案] |
| 2026-11-22 | read_page 抓 bwiki 词条页，前 60+ 行全是"编辑帮助/最近更改/全站搜索" | 正文容器按"文本最长"选，选中了含全站导航的 `#content`/`body`；`.mw-parser-output` 才是词条正文 | 改为**正文容器优先级**（article/.mw-parser-output/#mw-content-text…）+ 噪声容器剔除（.wiki-nav/#siteNotice/.mw-editsection…）+ 标题去重；新增 `--body-only` 丢列表 | [已修复] |
| 2026-11-22 | baike.baidu.com 全通道 403；zh.wikipedia.org / zh.m.wikipedia.org 连接重置或超时 | 百科返回反爬验证页（桌面/移动 UA + Referer 均 403）；维基本机网络层不可达（requests 超时 / 10054），四层提取器都救不了网络 | 如实标注：百科改用搜索结果摘要或其他源；维基需代理。**不是 read_page 的缺陷** | [环境限制] |
| 2026-11-28 | Bing 单引擎偶尔要 20-30 秒才返回 | 拆分测量：预热走 `www.bing.com` 实测 17-18s（DNS/重定向），真正搜索只要 0.2s；不是查询慢 | 预热改 `cn.bing.com` 且最多等 4s（best-effort，失败继续搜索）；所有引擎加单引擎硬上限 timeout+1s；实测 Bing 6.7s | [已修复] |
| 2026-11-28 | Firecrawl 免 key 调用偶发 402/429 | 免 key 通道按 IP 限流：402=免费额度用完，429=请求过密；免费档 1000 credits/月（约 500 次搜索） | 配 `secrets.json["firecrawl"]` 提高额度；`check_engines.py --engine firecrawl` 单独确认；不要把 Firecrawl 放进高频自动池 | [当前方案] |
| 2026-11-28 | Exa 无 key 返回 402 `X402_PAYMENT_REQUIRED`；TinyFish 无 key 返回 401 `MISSING_API_KEY` | 两家都需要 key；免费额度（Exa $10/月、TinyFish 12000 次/天）要先在各自控制台注册拿 key | key 放 `secrets.json` 的 `exa` / `tinyfish`；TinyFish 直连不稳时把 `tinyfish` 加进 `vpn_engines` | [当前方案] |

## 二、本机使用记录（各使用者自行扩充）

> 这一节记"因人而异"的问题：某台机器/某个账号/某种使用习惯特有的坑。格式随意，一行一条。

| 日期 | 现象 | 处置 |
|---|---|---|
| （示例）2026-10-01 | 本机未开梯子时 ddg_html 连接被重置 | 属预期（ddg 需梯子）；已由 vpn_engines 分流处理 |
| 2026-10-14 | 两个工作区共用 `~/.agents/skills` 同一个技能安装根 → cache.db / logs 互相污染（缓存互撞、日志混杂、升级即丢） | v3.3.1 起默认改**用户级数据目录**（`%LOCALAPPDATA%\advanced-web-search\`），本项自然消解 |

## 三、新增记录模板

```markdown
| YYYY-MM-DD | 什么现象（可复现步骤一句话） | 查到什么根因（怎么查的） | 怎么办的 | 当前方案/已终结/观察中/设计边界 |
```
