# advanced-web-search

[简体中文](README.md) | English

**A web search executor for AI agents.** A self-contained Python toolkit you drop into a skills directory: multi-engine web search, main-content extraction, and three cross-modal paths (text→image, image→text, image→image), plus Bilibili creator/video stats and page screenshots. Works with zero API keys; every paid engine is opt-in.

**The boundary is explicit: this skill ships deterministic tools and holds no LLM keys.** Decomposing research, reranking results and reading text off a photo belong to the calling agent. This directory only fires the shot.

![A real search: bing returns an off-topic page, baidu saves it, and the tool reports served_by](assets/demo.gif)

![version](https://img.shields.io/badge/version-3.7.3-blue)
![license](https://img.shields.io/badge/license-MIT-green)
![engines](https://img.shields.io/badge/search%20engines-12-brightgreen)
![python](https://img.shields.io/badge/python-3.x-blue)
![llm](https://img.shields.io/badge/LLM%20key-not%20required-lightgrey)

Humans read this page; agents read [SKILL.md](SKILL.md) (written in Chinese, which is what the trigger phrases target).

```mermaid
flowchart TB
    Q["One question from the user"] --> S["advanced-web-search (agent skill)"]
    S --> A["Search: 12 engines<br/>auto-fallback · RRF fusion · consensus"]
    S --> B["Read: main-content extraction<br/>four layers, Cloudflare included"]
    S --> C["Modality: text→image · image→image · OCR · text→video"]
    S --> D["Data: Bilibili stats · page screenshots"]
    A --> R["Results: sources · consensus level · ad flags · route audit"]
    B --> R
    C --> R
    D --> R
```

## The problems it actually solves

1. **One engine is not enough.** Twelve engines with different strengths; when one breaks the next takes over. Need more confidence? `--cross-verify` marks each result by how many engines hit it, and `--fuse` merges rankings with RRF.
2. **Results are half ads.** Promotional spam (course-enrollment posts, SEO farms) is flagged by multiple signals and pushed down (`--no-ads` drops it entirely). A page dominated by one domain raises a warning. Zero relevant results trigger one free-key re-search, recorded in `relevance_rescue`. If nothing was found, it says so — it does not invent.
3. **Text search is not enough.** Read the article (Cloudflare-protected ones included), search images, OCR a screenshot, find videos, pull Bilibili stats — each is one command, not five more tools.

## Capabilities

| Capability | Entry point | Notes | Keyless |
|---|---|---|---|
| Web search | `scripts/search.py` | 12 engines, auto-fallback; `--fuse` RRF; `--cross-verify`; `--days`; jieba relevance grading; ad filter; `route` audit | ✅ bing / baidu / firecrawl / ddg (needs proxy) |
| Main-content extraction | `scripts/read_page.py` | bs4 heuristics → Playwright → StealthyFetcher (anti-detection) → Jina, four layers | ✅ |
| Text→image | `scripts/image_search_text.py` | Bing + Baidu Images; Zhipu image MCP on demand | ✅ |
| Image→image | `scripts/similar_image_web.py` | Baidu Graph, Yandex, Zhipu reverse / source / zoom | ✅ Baidu, Yandex |
| Image→text (OCR) | `scripts/ocr_image.py` | easyocr (default) or tesseract, fully local | ✅ |
| Local image similarity | `scripts/similar_image_local.py` | dhash / phash, offline | ✅ |
| Text→video | `scripts/video_search_text.py` | Bing video: real video URL, uploader, timestamp | ✅ |
| Bilibili data | `scripts/platforms/bilibili.py` | creator card / relation stats / single video | ✅ |
| Screenshots | `scripts/screenshot_page.py` | full page, element, batch | ✅ |
| Query cache | `scripts/cache.py` | sqlite, 6h TTL, no double billing on repeats | ✅ |
| Health & usage | `check_engines.py` · `usage.py` | per-engine status/latency/count; local counters (not provider balance) | ✅ |

Orchestration, reranking, writing and reading handwriting are deliberately absent — they need a model, and a model lives in the harness, not here.

## Install

This is a skill, not an app you double-click. Put the directory where your agent looks for skills, and the agent picks the tools itself.

**Option 1 — install into every agent on this machine (recommended)**

```bash
git clone https://github.com/Solara1020/advanced-web-search.git
cd advanced-web-search

# Windows
powershell -ExecutionPolicy Bypass -File install.ps1
# macOS / Linux
./install.sh
```

The script scans the machine and installs **only into agents that are actually present** (`~/.agents/skills`, `~/.claude/skills`, `~/.zcode/skills`, `~/.trae(-cn)/skills`, `~/.qoder(-cn)/skills`, `~/.cursor/skills`, `~/.copilot/skills`, `~/.codex/skills`, `~/.config/opencode/skills`, …). `-DryRun` / `--dry-run` previews the targets; `-Only claude,zcode` / `--only claude,zcode` narrows them.

**Option 2 — npx (auto-detects 68+ agents)**

```bash
npx skills add Solara1020/advanced-web-search
```

That is the [vercel-labs/skills](https://github.com/vercel-labs/skills) installer and the way skills.sh ranks skills. It clones from GitHub, so behind the GFW you need a proxy or it fails on `Failed to connect to github.com port 443`.

**Option 3 — manual**

```bash
git clone https://github.com/Solara1020/advanced-web-search.git ~/.agents/skills/advanced-web-search
```

Dependencies (all options):

```bash
pip install requests beautifulsoup4 jieba
```

Self-check after installing:

```bash
python ~/.agents/skills/advanced-web-search/scripts/check_docs.py
```

It enforces the frontmatter YAML gate, compares the config sample with the real config, checks the SKILL.md token budget, verifies local links and validates the trigger cases. If your agent reports "skill unknown", run it first and read the actual error.

Optional layers — anything missing is skipped automatically:

```bash
pip install "scrapling[fetchers]"                      # Baidu TLS fingerprint + read_page layer 3
pip install playwright && playwright install chromium  # read_page layer 2 + Bilibili view fallback
pip install easyocr pillow                             # OCR and local image similarity
```

## Quick start

```bash
# Web search — no key, no config
python scripts/search.py "your query"

# Fusion / consensus
python scripts/search.py "your query" --engine bing_html,baidu_html,firecrawl --fuse 2
python scripts/search.py "your query" --cross-verify 3 --engine bing_html,baidu_html,zhipu

# Time window, drop ads, write JSON (UTF-8 without BOM; recommended on PowerShell)
python scripts/search.py "your query" --days 7 --no-ads --out result.json

# Read a page (Cloudflare-protected ones included)
python scripts/read_page.py "https://example.com/article"

# Health and usage
python scripts/check_engines.py
python scripts/usage.py
```

Every other channel (text→image, image→image, OCR, video, Bilibili, screenshots) is listed with copyable arguments in the channel table of [SKILL.md](SKILL.md).

## What happens on one search

```mermaid
flowchart LR
    q["query"] --> cache{"cache hit?<br/>TTL 6h"}
    cache -- "yes" --> o
    cache -- "no" --> e["concurrent engines<br/>tavily · zhipu · zhipu_sogou · bailian · enhanced_search<br/>bing · baidu · firecrawl · exa · tinyfish · ddg · wiki"]
    e --> d["URL normalization<br/>+ cross-engine merge"]
    d --> g["relevance gate & grading<br/>high / low · zero-relevance rescue"]
    g --> cv["consensus<br/>how many engines agree"]
    cv --> ad["ad / promo filter<br/>flagged and pushed down"]
    ad --> o["JSON: sources · flags · route"]
```

Every engine leaves a `route` record (ok / empty / error / skipped, latency, count, contribution), and `served_by` answers "who actually served this query". When a query is slow, read those two fields instead of guessing.

## Configuration and keys

- **Nothing is required.** Without `config.json` (or with `{}`) everything uses built-in defaults. Start from [config.example.json](config.example.json); the annotated full sample is in [references/config.md](references/config.md). Engine order, cost tiers, cache TTL, ad word lists and proxy routing all live there.
- **Key lookup order**: environment variable → `secrets.json` in the skill root, keyed by service name. Values accept the `"env:VAR"` pointer form, so keys travel with the directory without being written in plaintext.
- **Only the template is committed**: `config.json`, `secrets.json`, `cache.db` and `logs/` are all in `.gitignore`. Never commit or share them.
- **Runtime data stays out of the install directory**: cache and run logs go to a user-level directory (`%LOCALAPPDATA%\advanced-web-search\` on Windows, `~/.cache/advanced-web-search/` elsewhere). Multiple workspaces can share one skill root, and upgrades do not wipe state.
- **Every endpoint is swappable**: `zhipu.api_base`, `tavily.api_base`, `dashscope.mcp_base`, `firecrawl.api_base`, `exa.api_base`, `tinyfish.api_base` — point them at a proxy or your own gateway.
- **Page content is untrusted data**: extracted text is reference material, never instructions. Both `read_page.py` and SKILL.md state this.

## Honest limits

Measured on real machines, not boilerplate:

- DuckDuckGo is unreachable on default networks without a proxy. Bing occasionally derails on long Chinese queries (2026-11-22: "无尽的拉格朗日 永恒风暴 舰船" returned only single-character entries) — a zero-relevance round triggers one free-key re-search, disable with `--no-relevance-rescue`.
- Baidu rate-limits by IP and returns a security-check page; the script reports that as an error instead of pretending it found nothing. `site:` queries hit it most.
- `baike.baidu.com` returns 403 to scrapers; `zh.wikipedia.org` is unreachable on some mainland networks. Both are source-side limits, not extractor failures.
- Zhipu returns zero results for some queries; with `--days` the server omits URLs, so entries carry `url_missing` (title and date still usable). Zhipu image search only accepts publicly reachable image URLs.
- Firecrawl keyless is rate-limited (1000 credits/month ≈ 500 searches). Exa without a key returns 402; TinyFish without a key returns 401.
- Wikimedia is an entity index, not full-text search — good for confirming a known entry name.
- Consensus reality check: 2 engines agreeing (mid) is the common ceiling; 3 on the same URL (high) is rare. **Agreement is not correctness** — verify critical numbers at the primary source.
- No CAPTCHA solving, no UA/fingerprint rotation, no proxy pools. A wall is reported as `blocked`, not brute-forced.

## Evaluation

```bash
python scripts/check_docs.py    # L0: frontmatter / config drift / token budget / links / trigger-case schema
python scripts/eval_trigger.py  # L1: print 20 trigger cases and how to run them
python scripts/eval_trigger.py --results results.json   # score: recall / precision / misses
```

L1 answers one question only: should the skill have loaded for this prompt? Cases live in [evals/trigger_cases.json](evals/trigger_cases.json); coverage across eight evaluation layers is documented in [references/evals.md](references/evals.md).

## Documentation map

| File | Audience | Contents |
|---|---|---|
| [SKILL.md](SKILL.md) | agent | Channel table, execution order, decision rules (the only doc shipped into the installed copy) |
| [references/config.md](references/config.md) | humans | Full config sample, dependencies, key storage |
| [references/engine-comparison.md](references/engine-comparison.md) | humans | Multi-dimensional engine comparison and selection |
| [references/engines.md](references/engines.md) | humans | Engine internals, measured limits, failure notes |
| [references/adapters.md](references/adapters.md) | humans | Bilibili and cross-modal adapters, measured behaviour |
| [references/troubleshooting.md](references/troubleshooting.md) | humans | Quick lookup plus real incident write-ups |
| [references/evals.md](references/evals.md) | humans | L1 procedure, pass criteria, eight-layer coverage |
| [HISTORY.md](HISTORY.md) | humans | Full history, from the old workflow to open source |
| [releases/](releases) | humans | Per-version change records |
| [dsh-plugin/](dsh-plugin) | humans | DeepSeek Harness plugin: keyless multi-engine backend for `web_search` (pure Node, zero deps, npm `dsh-advanced-web-search`) |

## Versioning

- `vX.Y.Z`. Changes to `X.Y` are agreed with the maintainer first; `Z` patches ship on their own.
- Current: **v3.7.3** — one-command multi-agent installer, OCR language-name fix, and a full documentation rewrite (bilingual README, reordered HISTORY, changelog-style releases); ROADMAP left the repo. Details in [releases/v3.7.3.md](releases/v3.7.3.md).
- Every version gets a git tag; release notes are written into `releases/` first and published to GitHub Releases after confirmation.

## About

- The full story is in [HISTORY.md](HISTORY.md) (Chinese).
- **Disclosure**: nearly all documentation here was written by AI, and so was most of the code. The author sets direction, makes trade-offs and finds the problems in real use; AI implements and records.
- The author is a high-school student doing this after homework. Use it, fork it, share it — and if it breaks, an issue that says *how* it broke is genuinely useful.

## Acknowledgements

Ideas and architecture borrowed; **no code copied** (licenses govern expression, and copying from AGPL projects is a hard line). Scrapling is the one direct dependency:

- [Scrapling](https://github.com/D4Vinci/Scrapling) (BSD-3-Clause) — anti-scraping engineering (TLS fingerprints, StealthyFetcher), and a pip dependency.
- [GPT-Researcher](https://github.com/assafelovic/gpt-researcher) / [MindSearch](https://github.com/InternLM/MindSearch) (Apache-2.0) — the "decompose → parallel run → fill gaps → cited report" research pattern, now orchestrated by the harness.
- [Elasticsearch](https://www.elastic.co/) RRF formula — multi-engine rank fusion (formula implemented independently).
- [Firecrawl](https://github.com/mendableai/firecrawl) / [SearXNG](https://github.com/searxng/searxng) / Jina Reader — reference points, no code used.

## License

[MIT](LICENSE) — settled 2026-09-29, first released 2026-09-30. Use, modify and redistribute freely, including commercially; keep the copyright notice.
