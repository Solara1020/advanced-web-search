#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地调用计数：从运行日志统计每引擎每月被调用多少次。

⚠️ 这是**本地计数，不是服务商余额**：只统计本机 skill 发出的请求，
不含其他客户端/其他机器的调用，也不代表剩余额度。免费额度以服务商控制台为准。

用法:
  python scripts/usage.py                 # 最近 6 个月
  python scripts/usage.py --months 12
  python scripts/usage.py --json
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from common import load_config, setup_stdio, user_data_dir


def _log_dir(config):
    cfg = config.get("log_runs") or {}
    return Path(cfg.get("dir") or (user_data_dir() / "logs"))


def main():
    setup_stdio()
    ap = argparse.ArgumentParser(description="本地引擎调用计数（非服务商余额）")
    ap.add_argument("--months", type=int, default=6, help="读取最近 N 个月的 runs_YYYYMM.jsonl")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    config = load_config()
    d = _log_dir(config)
    files = sorted(d.glob("runs_*.jsonl"))[-max(1, args.months):]
    if not files:
        print(f"没有运行日志：{d}（先跑几次 search.py；config.log_runs.dir 可改位置）")
        return

    agg = defaultdict(lambda: {"calls": 0, "ok": 0, "empty": 0, "error": 0,
                               "legacy": 0, "last": ""})
    queries, files_used = 0, []
    for f in files:
        files_used.append(f.name)
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except Exception:
                continue
            if not row.get("query"):
                continue
            queries += 1
            ts = row.get("ts") or ""
            route = row.get("route")
            if isinstance(route, list) and route:
                for rec in route:
                    st, eng = rec.get("status"), rec.get("engine")
                    if not eng or st not in ("ok", "empty", "error"):
                        continue  # skipped/abandoned 未真正发出请求，不计调用
                    a = agg[eng]
                    a["calls"] += 1
                    a[st] += 1
                    a["last"] = max(a["last"], ts)
            else:
                # 旧日志没有 route，只能按 engine_used 近似（只含成功引擎）
                for eng in row.get("engine_used") or []:
                    a = agg[eng]
                    a["calls"] += 1
                    a["ok"] += 1
                    a["legacy"] += 1
                    a["last"] = max(a["last"], ts)

    rows = [{"engine": k, **v} for k, v in sorted(agg.items(), key=lambda x: -x[1]["calls"])]
    if args.json:
        print(json.dumps({"logs": files_used, "queries": queries, "engines": rows},
                         ensure_ascii=False, indent=2))
    else:
        print(f"日志：{', '.join(files_used)}")
        print(f"查询数：{queries}")
        print(f"{'引擎':<16} {'调用':>6} {'ok':>6} {'empty':>6} {'error':>6} {'旧日志':>6}  最近一次")
        print("-" * 88)
        for r in rows:
            print(f"{r['engine']:<16} {r['calls']:>6} {r['ok']:>6} {r['empty']:>6} "
                  f"{r['error']:>6} {r['legacy']:>6}  {r['last']}")
        print("\n注：这是本机 skill 的调用计数，不是服务商余额，也不含其他客户端/其他机器的调用；")
        print("    免费额度与剩余量以各服务商控制台为准。")


if __name__ == "__main__":
    main()
