#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""L1 触发评测记分器：给样本、收结果、算召回/精确率。

触发是模型行为，不是脚本能单独判断的：
- 本脚本负责「样本校验 + 跑法清单 + 结果记分」，不调用模型。
- 实际跑法：每个 prompt 开一个干净会话，记录 advanced-web-search 是否被加载；
  把结果写成 {"results":[{"id":"pos-001","triggered":true}, ...]}，再喂给 --results。

用法:
  python scripts/eval_trigger.py                       # 打印跑法清单
  python scripts/eval_trigger.py --json                # 机器可读样本摘要
  python scripts/eval_trigger.py --results results.json
  python scripts/eval_trigger.py --results results.json --json
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CASES = ROOT / "evals" / "trigger_cases.json"
CATEGORIES = {"positive", "negative", "boundary"}


def load_cases(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases, list):
        raise ValueError("样本文件必须是 {\"cases\": [...]} 或数组")
    return cases


def validate(cases):
    problems = []
    if not (15 <= len(cases) <= 40):
        problems.append(f"样本数 {len(cases)}，建议 15-40 条（报告起步 10-20，发布 30-50）")
    ids = [c.get("id") for c in cases]
    if len(set(ids)) != len(ids):
        problems.append("存在重复 id")
    pos = neg = 0
    for c in cases:
        cid = c.get("id") or "<missing-id>"
        if not c.get("prompt"):
            problems.append(f"{cid}: prompt 为空")
        if not isinstance(c.get("expected_trigger"), bool):
            problems.append(f"{cid}: expected_trigger 必须是 true/false")
        if c.get("category") not in CATEGORIES:
            problems.append(f"{cid}: category 必须是 positive/negative/boundary")
        if c.get("expected_trigger") is True:
            pos += 1
        elif c.get("expected_trigger") is False:
            neg += 1
    if pos < 5:
        problems.append(f"正样本只有 {pos} 条，建议至少 5 条")
    if neg < 5:
        problems.append(f"负样本只有 {neg} 条，建议至少 5 条")
    boundary = sum(1 for c in cases if c.get("category") == "boundary")
    if boundary < 2:
        problems.append(f"边界样本只有 {boundary} 条，建议至少 2 条")
    return problems


def _norm_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ("true", "yes", "y", "1", "触发"):
            return True
        if s in ("false", "no", "n", "0", "未触发"):
            return False
    if isinstance(v, (int, float)) and v in (0, 1):
        return bool(v)
    return None


def load_results(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rows = data.get("results") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        raise ValueError("结果文件必须是 {\"results\": [...]} 或数组")
    out = {}
    for r in rows:
        if not isinstance(r, dict) or not r.get("id"):
            continue
        out[str(r["id"])] = _norm_bool(r.get("triggered"))
    return out


def score(cases, results):
    counts = {"tp": 0, "fn": 0, "fp": 0, "tn": 0}
    by_cat = {}
    errors, missing = [], []
    for c in cases:
        cid = str(c.get("id"))
        exp = bool(c.get("expected_trigger"))
        cat = c.get("category") or "unknown"
        d = by_cat.setdefault(cat, {"tp": 0, "fn": 0, "fp": 0, "tn": 0})
        if cid not in results or results[cid] is None:
            missing.append(cid)
            continue
        act = bool(results[cid])
        if exp and act:
            counts["tp"] += 1
            d["tp"] += 1
        elif exp and not act:
            counts["fn"] += 1
            d["fn"] += 1
            errors.append({"id": cid, "type": "漏触发", "prompt": c.get("prompt"),
                           "expected": True, "actual": False})
        elif not exp and act:
            counts["fp"] += 1
            d["fp"] += 1
            errors.append({"id": cid, "type": "误触发", "prompt": c.get("prompt"),
                           "expected": False, "actual": True})
        else:
            counts["tn"] += 1
            d["tn"] += 1
    total = sum(counts.values())
    recall = counts["tp"] / (counts["tp"] + counts["fn"]) if (counts["tp"] + counts["fn"]) else None
    precision = counts["tp"] / (counts["tp"] + counts["fp"]) if (counts["tp"] + counts["fp"]) else None
    accuracy = (counts["tp"] + counts["tn"]) / total if total else None
    return {"counts": counts, "by_category": by_cat, "errors": errors,
            "missing": missing, "total": total,
            "recall": recall, "precision": precision, "accuracy": accuracy}


def _pct(v):
    return "n/a" if v is None else f"{v * 100:.1f}%"


def main():
    ap = argparse.ArgumentParser(description="L1 触发评测记分器（不调用模型）")
    ap.add_argument("--cases", default=str(DEFAULT_CASES))
    ap.add_argument("--results", help="记录好的结果 JSON")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    cases = load_cases(args.cases)
    problems = validate(cases)
    if problems:
        print("✗ 样本未通过校验：")
        for p in problems:
            print("   -", p)
        sys.exit(1)

    if not args.results:
        if args.json:
            print(json.dumps({"cases": len(cases), "categories": {
                c: sum(1 for x in cases if x.get("category") == c)
                for c in sorted(CATEGORIES)}}, ensure_ascii=False, indent=2))
        else:
            print(f"样本 {len(cases)} 条："
                  f"正 {sum(1 for c in cases if c.get('expected_trigger'))} / "
                  f"负 {sum(1 for c in cases if not c.get('expected_trigger'))}")
            print("\n跑法：每条 prompt 开一个干净会话，只记录 advanced-web-search 是否被加载。")
            for c in cases:
                mark = "该触发" if c.get("expected_trigger") else "不该触发"
                print(f"  [ ] {c['id']:<8} {mark:<4} {c.get('category',''):<8} {c.get('prompt','')}")
            print("\n结果格式：{\"results\":[{\"id\":\"pos-001\",\"triggered\":true}, ...]}")
            print("然后跑：python scripts/eval_trigger.py --results results.json")
        return

    results = load_results(args.results)
    s = score(cases, results)
    if args.json:
        print(json.dumps(s, ensure_ascii=False, indent=2))
        return
    c = s["counts"]
    print(f"样本 {len(cases)} 条；已记录 {s['total']} 条；缺失 {len(s['missing'])} 条")
    print(f"TP={c['tp']}  FN={c['fn']}  FP={c['fp']}  TN={c['tn']}")
    print(f"召回率（该用有没有用）={_pct(s['recall'])}  "
          f"精确率（用时是不是真该用）={_pct(s['precision'])}  "
          f"准确率={_pct(s['accuracy'])}")
    for cat in sorted(s["by_category"]):
        d = s["by_category"][cat]
        print(f"  {cat:<9} TP={d['tp']} FN={d['fn']} FP={d['fp']} TN={d['tn']}")
    if s["missing"]:
        print(f"\n缺失结果：{', '.join(s['missing'])}")
    if s["errors"]:
        print("\n错判：")
        for e in s["errors"]:
            print(f"  - [{e['type']}] {e['id']} {e['prompt']}")
    print("\n注：触发是模型行为；本分数只反映这批样本+这次会话，不是永久结论。")


if __name__ == "__main__":
    main()
