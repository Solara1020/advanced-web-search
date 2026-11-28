#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""逐引擎体检：逐个调用并报告状态/耗时/结果数（借鉴 dsh-grok-search 的「测试连接」）。

默认只体检免 key 引擎（bing_html / baidu_html / ddg_html / firecrawl）；
付费/需 key 引擎要 --include-paid 或 --engine 显式点名——体检也会消耗额度，不偷偷跑。

用法:
  python scripts/check_engines.py                     # 免 key 四家
  python scripts/check_engines.py --include-paid      # 再加上全部需 key 引擎（缺 key 会标 missing_key）
  python scripts/check_engines.py --engine firecrawl,baidu_html --query "测试词"
  python scripts/check_engines.py --json              # 机器可读
"""
import argparse
import json
import sys
import time

from common import api_key, load_config, setup_stdio
import engines
import search

FREE = ("bing_html", "baidu_html", "ddg_html", "firecrawl")
PAID = ("tavily", "exa", "tinyfish", "zhipu", "zhipu_sogou", "bailian", "enhanced_search", "wiki")
KEY_REQUIRED = set(PAID)
# 这些引擎共用别的 key（wiki 走智谱 MCP；bailian/enhanced 走 dashscope）
KEY_ALIASES = {"wiki": "zhipu", "bailian": "dashscope",
               "enhanced_search": "dashscope", "zhipu_sogou": "zhipu"}


def _has_key(name, config):
    return bool(api_key(KEY_ALIASES.get(name, name), config))


def main():
    setup_stdio()
    ap = argparse.ArgumentParser(description="逐引擎体检（状态/耗时/结果数）")
    ap.add_argument("--engine", help="逗号分隔引擎名；默认免 key 四家")
    ap.add_argument("--include-paid", action="store_true", help="把需 key 引擎也逐个检查（会消耗额度）")
    ap.add_argument("--query", default="OpenAI", help="体检查询词（默认 OpenAI）")
    ap.add_argument("--count", type=int, default=3, help="每个引擎取几条（默认 3）")
    ap.add_argument("--timeout", type=int, default=20)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--strict", action="store_true", help="有 error/empty 时 exit 1（默认只看报告）")
    args = ap.parse_args()
    config = load_config()

    if args.engine:
        names = [x.strip() for x in args.engine.split(",") if x.strip()]
    else:
        names = list(FREE)
        if args.include_paid:
            names += list(PAID)

    seen, results = set(), []
    for name in names:
        if name in seen:
            continue
        seen.add(name)
        if name not in engines.ENGINES:
            results.append({"engine": name, "status": "unknown_engine", "ms": 0,
                            "results": 0, "error": "未知引擎"})
            continue
        if name in KEY_REQUIRED and not _has_key(name, config):
            results.append({"engine": name, "status": "missing_key", "ms": 0,
                            "results": 0, "error": "未配置 key（secrets.json 或环境变量）"})
            continue
        t0 = time.time()
        try:
            items = search._call_engine(name, args.query, args.count,
                                        args.timeout, config)
            ms = int((time.time() - t0) * 1000)
            if items:
                results.append({"engine": name, "status": "ok", "ms": ms,
                                "results": len(items),
                                "first": (items[0].get("title") or "")[:80]})
            else:
                results.append({"engine": name, "status": "empty", "ms": ms,
                                "results": 0, "error": "零结果（解析正常或页面无结果）"})
        except KeyError as e:
            ms = int((time.time() - t0) * 1000)
            results.append({"engine": name, "status": "missing_key", "ms": ms,
                            "results": 0, "error": str(e)[:160]})
        except Exception as e:
            ms = int((time.time() - t0) * 1000)
            results.append({"engine": name, "status": "error", "ms": ms,
                            "results": 0,
                            "error": f"{type(e).__name__}: {str(e)[:160]}"})

    if args.json:
        print(json.dumps({"query": args.query, "results": results},
                         ensure_ascii=False, indent=2))
    else:
        print(f"体检查询：{args.query}（每引擎 {args.count} 条）")
        print(f"{'状态':<12} {'引擎':<16} {'耗时':>8} {'结果':>4}  首条/错误")
        print("-" * 96)
        for r in results:
            detail = r.get("first") or r.get("error") or ""
            print(f"{r['status']:<12} {r['engine']:<16} {r['ms']:>6}ms {r['results']:>4}  {detail}")
        print("\n注：missing_key 表示未配置凭据，不代表引擎本身不可用；"
              "empty 与 error 分开报，空结果不等于 Key 失效。")

    if args.strict and any(r["status"] in ("error", "empty") for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
