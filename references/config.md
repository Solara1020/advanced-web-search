# 自定义配置、依赖与密钥

`config.json` 与 `SKILL.md` 同级，字段全可选，缺啥用默认值；没有该文件（或留 `{}`）也能直接用。专门需求在这里调，别改脚本。

## config.json 样例

```json
{
  "engine_priority": ["tavily", "zhipu", "bailian", "enhanced_search", "bing_html", "baidu_html", "firecrawl", "exa", "tinyfish", "ddg_html"],
  "default_count": 10,
  "default_language": "zh",
  "timeout_seconds": 15,
  "download_dir": "C:/temp/images",   // 文搜图 --out 默认目录
  "ocr_langs": ["ch_sim", "en"],
  "rescore_domains": ["gov.cn", "edu.cn"],  // 来源域名优先排序
  "block_domains": [],                   // 域名黑名单（命中即剔）
  "extra_headers": {},                   // 对抗特定站点反爬的补充头
  "api_keys": { "tavily": "env", "dashscope": "env", "exa": "env", "tinyfish": "env", "firecrawl": "env" },  // 只写 env 占位，明文会被忽略
  "proxy_vpn": "http://127.0.0.1:7890",  // 梯子代理（vpn_engines 名单内引擎走它，其余直连）
  "vpn_engines": ["ddg_html"],           // tinyfish 直连不稳时也加进来
  "tavily": { "api_base": "https://api.tavily.com", "search_depth": "basic" },  // 端点/深度可换；Free 1000 credits/月
  "dashscope": { "mcp_base": "https://dashscope.aliyuncs.com/api/v1/mcps" },    // bailian/enhanced 共用前缀
  "firecrawl": { "api_base": "https://api.firecrawl.dev/v2/search" },  // 免 key 可用（低速率）；Free 1000 credits/月
  "exa": { "api_base": "https://api.exa.ai/search", "search_type": "lite" },  // 需 EXA_API_KEY；Free $10/月≈2500 次 Lite
  "tinyfish": { "api_base": "https://api.search.tinyfish.ai", "location": "CN", "language": "zh" },  // 需 TINYFISH_API_KEY；Free 12000 次/天
  "cache": { "enabled": true, "ttl_hours": 6, "path": "" },  // 查询缓存（sqlite）；时效敏感 --no-cache 或调小 ttl
  "cross_verify": { "engines": 3, "title_overlap": 0.6, "min_number_engines": 2 },  // --cross-verify 默认并发引擎数/标题归并阈值/数字共识门槛
  "ad_filter": { "enabled": true, "min_signals": 2,     // 招生广告/软文：>=2 组信号才判；只打标下沉，--no-ads 才删
                 "keywords": [], "strong_keywords": [], "brand_keywords": [],  // 在内置词表之上追加
                 "whitelist_domains": [] },             // 在内置 gov.cn/edu.cn/chsi.com.cn/cqksy.cn 等之上追加豁免域
  "mcp": { "broker_base": "https://open.bigmodel.cn/api/mcp-broker/proxy/{service}/mcp",
           "services": { "wiki": "wiki", "image-search": "image-search" } },  // 智谱 MCP（用 secrets.json 的 zhipu key）
  "embed": { "enabled": false, "model": "text-embedding-3-large", "batch": 50 },
  "rerank": { "enabled": false, "model": "qwen3-rerank", "topk": 20 },  // /v1/rerank 真端点，失败自动回退余弦
  "image_engines": ["zhipu_image", "baidu_image", "yandex"],  // zhipu_image 仅对公网图 URL 生效（本地文件自动跳过）
  "deep_search": { "planner_model": "deepseek-flash", "writer_model": "deepseek-flash",
                   "max_llm_calls": 4, "max_engine_calls": 12, "rounds": 2, "fuse": 2 },  // planner/writer 走 DeepSeek 官方直连（2026-10-15）；换模型只改这两个字段
  "log_runs": { "enabled": true },        // 运行日志（logs/runs_YYYYMM.jsonl，已 gitignore）：schema v2，含 run_id/trace_id/task_id/actor/attempt/route；false 关闭
  "dedupe": { "enabled": true, "title_threshold": 0.85 },  // 标题模糊去重合并（同事件转载折叠为"代表+other_sources"）；--no-merge 单次关
  "rescue": { "enabled": true, "engines": [], "allow_paid": false },  // 空结果救援：默认只换免 key 引擎；付费需显式列 engines 或 allow_paid
  "relevance_rescue": { "enabled": true, "max_engines": 2, "engines": [] },  // 零相关救援：默认只用免 key 引擎（含 firecrawl）；付费引擎需显式列在 engines
  "deadline_seconds": 0,                  // 并发搜索：首引擎成功后再等 N 秒即放弃慢引擎（0=关；--deadline 可覆盖）
  "zhipu": { "search_engine": "search_std" }  // 可换 search_pro(0.03)/search_pro_sogou(0.05)/search_pro_quark(0.05)
}
```

> 改了 `config.json` 后跑一遍 `python scripts/check_docs.py`：比对样例与实际 config 的关键字段，漂移即报警（2026-09 曾漂 16 天没人发现）。

## 依赖清单（可选层，缺哪层哪层自动跳过）

- 必需：requests、beautifulsoup4、jieba（相关性分档）。
- 增强层：scrapling[fetchers]（百度 TLS 指纹引擎 + read_page 第三层反检测；用系统 Chrome 免下 chromium：`common.find_chrome()` 自动探测）、playwright（read_page 第二层 + B 站 view 兜底；需 `playwright install chromium`）、easyocr（OCR）、Pillow（本地图搜图）。
- API 层：`TAVILY_API_KEY` / `DASHSCOPE_API_KEY` 环境变量、DeepSeek 官方 key（`DEEPSEEK_API_KEY` 或 `secrets.json["deepseek"]`；deep_search 的 planner/writer 走 `https://api.deepseek.com/v1`）、智谱 key（`secrets.json["zhipu"]`；zhipu 引擎 + wiki + 图像搜索 MCP 共用，按次计费 0.01 元起）；可选免费额度引擎：`EXA_API_KEY`（$10/月）、`TINYFISH_API_KEY`（12000 次/天）、`FIRECRAWL_API_KEY`（可选，免 key 已可用）。

## 密钥存放（跨 CLI 迁移）

读取优先级：**环境变量 → `secrets.json`（skill 根目录）→ 各 CLI 私有配置兜底**。

- `secrets.json` 与 `SKILL.md` 同级，结构 `{"deepseek": "...", "tavily": "...", "dashscope": "...", "zhipu": "..."}`，键名即服务名；`deepseek` 为现任 LLM 通道（DeepSeek 官方直连）。
- 换 CLI 迁移时把整个 skill 目录拷走即带走密钥，新环境无需重配 env。
- ⚠️ 该文件含明文 key：仅限本机与私有迁移，**禁止提交公共仓库/共享/截图**。
- env 存在时优先于 `secrets.json`（不破坏已有部署）。
