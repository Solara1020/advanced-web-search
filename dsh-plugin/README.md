# dsh-advanced-web-search

**一个 DeepSeek Harness（DSH）插件**：给 harness 的 `web_search` 工具装上一个**免密钥、免 Python 的多引擎搜索后端**。装上就能搜，不需要任何 API key，不需要装依赖。

> 它是 [advanced-web-search](https://github.com/Solara1020/advanced-web-search) 的 DSH 落地形态。两者关系见文末。

## 它解决什么问题

DSH 的 `web_search` 工具本身不联网，它把请求交给 `ctx.web` 这个搜索接缝，由接缝挑一个「搜索提供方」去干活。官方基础包里把这个提供方钉死成 `deepseek-official`，而那一路需要 DeepSeek 账号或 `DEEPSEEK_API_KEY`。于是：**没登录 DeepSeek 账号的部署，`web_search` 一调用就报**

```
configured web provider "deepseek-official" is not registered
```

本插件注册一个 `advanced-web-search` 提供方，并把自己接管成 `web_search` 的搜索后端。免密钥，纯 Node 实现——**没有 Python、没有 pip、没有 API key**。

## 安装

在 DSH 的 **插件**页里搜 `dsh-advanced-web-search` 点安装；或用命令行：

```bash
dsh plugin --profile <你的 profile 名> add dsh-advanced-web-search
```

本地目录安装（开发/未发布时）：在插件页用「从目录安装」选本目录，或由 harness 的 `plugin_manager` 以 `install_bundle` 指向本目录的绝对路径。

装完**不需要重启**会话即可生效（新装 bundle 走热加载）；插件页里那一行的标题与描述来自 `locale/zh.json`、`locale/en.json`。

## 它做了什么改动（透明说明）

bundle 的 `cordis.patch.yml` 里有两件事，都写在文件注释里：

1. **插入**本插件这一行（注册提供方）；
2. **改写 `web` 那一行的 config**，把 `searchProvider` 指向本插件：

```yaml
- id: web
  config:
    searchProvider: advanced-web-search
    fetchProvider: http      # 保持官方自带的匿名抓取后端不变
```

第 2 条是必需的：搜索接缝是"**配置的提供方优先**"，只要官方那个钉死的 id 还在，本插件注册了也不会被选中。整行 config 会被替换，所以 `fetchProvider` 也照样写回去（保持原值）。

> 如果你本来就用着别的搜索后端（比如 DeepSeek Search API），装上本插件会把它顶掉。改回办法：把你自己的 bundle patch 放在本插件之后，或在 `web` 行把 `searchProvider` 改回原值。

## 配置项

在插件行的 config 里写，未写的用默认值。**未知键会直接报错**（不静默忽略）。

| 键 | 默认 | 含义 |
|---|---|---|
| `engines` | `["bing", "ddg", "baidu"]` | 用哪些引擎、什么优先级。引擎失败自动跳过；全部无结果才算搜索失败 |
| `defaultMaxResults` | `10` | 调用方没给条数上限时返回多少条 |
| `timeoutMs` | `12000` | 单个引擎的单次请求超时 |
| `graceMs` | `2000` | 已有引擎出结果后，留给慢引擎的宽限窗口（到点就掐掉它们） |
| `language` | `zh-CN,zh;q=0.9,en;q=0.8` | 发给引擎的 `Accept-Language` |
| `preferredDomains` | `[]` | 这些域名在同等共识度下排前面（如 `["gov.cn", "edu.cn"]`） |
| `blockedDomains` | `[]` | 这些域名直接丢弃（含其子域） |

例：只要免 key 的两个中文引擎、结果给 5 条：

```yaml
- id: dsh-advanced-web-search
  config:
    engines: ["bing", "baidu"]
    defaultMaxResults: 5
```

## 搜索是怎么做的

- **并发问所有引擎，按"共识"排序**：同一网址被越多引擎独立返回，排名越靠前——单个引擎的 SEO 排序无法独自决定答案。
- **URL 归一化去重**：去掉 `utm_*`、`gclid`、`spm` 等只标记点击的参数，去尾斜杠、去 `www.`，同一篇文档不会被列三次。**端口与 `#` 片段一律保留**——`#/article/1` 与 `#/article/2` 是不同页面，把它们合并成一条等于给出错误的文档，宁可贵一点列出两条。
- **引擎预热**：百度对"从没访问过首页"的客户端返回的是安全验证页而不是结果，所以它先取一次首页 Cookie 再搜（实测：无 Cookie 1438 字节验证页 / 有 Cookie 983KB 正常结果页）。Bing 同样预热——上游开发记录过冷请求返回离题诱饵，本机复测**未复现**（冷请求与预热请求返回完全相同的 10 条），保留它是为那类只会发生在陌生出口 IP 上的情况买保险，代价是每次进程首次搜索多 170～500ms。
- **宽限窗口而不是等最慢的**：第一个出结果的引擎一返回，其余引擎只再等 `graceMs`，到点用 `AbortController` 掐掉。没有这一步，一个连不上的引擎会把每次搜索都拖到超时（实测 10.5s → 2.2～3.1s）。**整次搜索另有硬上界 `timeoutMs + graceMs`**，即使某个引擎完全不理会取消也会返回。
- **单个引擎失败不算失败**：只要有一个引擎出结果就正常返回；全部无结果才失败。失败与取消都以 `WEB_PROVIDER_ERROR` / `WEB_ABORTED` 开头写在**错误消息文本**里——本插件不 import harness 的任何包，而工具层只给 `HarnessError` 附加结构化 `info.code`，所以模型看到的是消息文本而不是结构化字段。

## 实测与诚实边界（2026-11-08，本机）

| 引擎 | 结果 |
|---|---|
| Bing HTML | **稳定可用**，约 0.8～1.2s，一次 10 条（`count=20` 被 Bing 截到 10），中文结果相关；冷请求与预热请求结果相同 |
| DuckDuckGo HTML | 本机**不可达**（`fetch failed`，约 10s 超时）；境外网络可用，可用时参与融合 |
| Baidu HTML | **按 IP 限流、时好时坏**：当天首次实测 15～18 条结构化结果可用，连续请求若干次后整页变成「百度安全验证」并持续约半小时，之后自行恢复（同日二次观测到恢复，15 条）。被限流时快速返回 0 条并静默跳过，不影响搜索 |

三个引擎并发、单次搜索 2.2～3.1s，每条结果带标题与摘要。

**关于条数**：内置 `web_search` 工具**每次都自带上限**（`searchMaxResults`，默认 8），所以实际端到端返回 ≤8 条；`defaultMaxResults: 10` 只对不带上限的调用方生效（测过：不带上限 → 10 条，`maxResults: 3` → 3 条）。也因此 `truncated` 在真实工具路径上恒为 `false`——条数在本插件内就已裁到调用方要的数目，搜索接缝没有再截一次，工具那行「Showing the first N sources」不会出现。

**失败路径的上界**：三个引擎全部失败时，整次搜索在 `timeoutMs + graceMs`（默认 14s）内一定返回，不会等最慢的那个——单个引擎的失败耗时由它自己的 `timeoutMs`（默认 12s，与 DuckDuckGo 在本机 `fetch failed` 的 ~10s 吻合）决定。

**边界**：本插件只做"搜索"。网页正文抓取仍走官方 `web-fetch-http`（`web_fetch` 工具），B站站内数据、图搜图、OCR、深度研究这些**没有**搬进来——它们属于 Python skill 的能力，需要 Python 运行时，与"任何 DSH 用户装上就能用"的目标冲突。

## 与 advanced-web-search skill 的关系

| | skill（`advanced-web-search`） | 本插件 |
|---|---|---|
| 面向 | 已装 Python 环境、需要全能力（9 引擎 / 正文提取 / 图搜 / OCR / 深度研究） | 任何 DSH 用户，只要 `web_search` 能用 |
| 依赖 | Python 3 + requests/bs4/jieba（增强层更多） | **零依赖**，纯 Node `fetch` |
| 入口 | 模型读 SKILL.md 后自己跑脚本 | 注册进 `ctx.web`，由内置 `web_search` 工具调用 |

两者可以并存，互不冲突：插件管 `web_search`，skill 管它自己那套脚本。

## 已知限制

- 只覆盖免密钥的 HTML 通道；付费/API 引擎（Tavily、智谱、Exa 等）不在内。
- HTML 解析按各引擎当前结果容器的标记匹配；引擎改版会让对应解析返回 0 条（表现为该引擎不参与），不会报错崩溃。
- 百度通道的可用性取决于你的出口 IP 历史，不由本插件控制。
- 百度少数结果拿不到真实目标地址时会退化成它自己的跳转链接，此时该条按去重规则被丢弃。

## License

MIT，署名 Steve Y. Y. Xiang (Solara1020)。
