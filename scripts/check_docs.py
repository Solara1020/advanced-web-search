#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""文档防漂移校验：核对 SKILL.md 的 config 样例 与 实际 config.json 的关键字段是否一致。

用法:
  python scripts/check_docs.py          # 在 skill 根目录跑；一致 exit 0，不一致 exit 1
依赖: 仅标准库。
背景: 2026-09 实锤过一次漂移（deep_search 模型名 config 改了、SKILL.md 样例漂了 16 天没人发现）。
      本脚本把"关键字段"作为白名单逐一比对；样例带 // 注释，解析前先按字符串感知方式剥注释。
范围: 只比白名单字段（不全文比对，避免注释/排版差异误报）。
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 关键字段白名单（config 与文档样例必须一致）
KEYS = [
    "engine_priority", "default_count", "image_engines",
    "cross_verify.engines", "cross_verify.title_overlap",
    "ad_filter.enabled", "ad_filter.min_signals",
    "cache.enabled", "cache.ttl_hours",
    "deep_search.planner_model", "deep_search.writer_model",
    "zhipu.search_engine",
    "log_runs.enabled", "dedupe.enabled", "dedupe.title_threshold",
    "rescue.enabled", "deadline_seconds",
]


def verify_frontmatter(md_text):
    """SKILL.md frontmatter 校验（YAML 闸门，发布前必过）。

    2026-10 实锤事故：description 块标量正文**顶格**（未缩进）= 非法 YAML——宽松解析器
    能过、消费方严格解析器（如 DSH 的 yaml.parse）会**静默丢弃整条 skill 且无任何报错**。
    「验证工具与消费方不是同一个解析器时，'我这儿过了'不构成修复证据」——本闸门把这类
    问题挡在发布前：①结构性检查（name kebab-case / description 存在 / 块标量缩进 / 行尾）；
    ②装了 PyYAML 时做严格解析复核（软依赖，缺了不影响）。
    返回 (problems: list[str], info: str)。"""
    problems = []
    if not md_text.startswith("---"):
        return ["frontmatter 缺失（首行不是 ---）"], ""
    m = re.match(r"^---\r?\n(.*?)\r?\n---(\r?\n|$)", md_text, re.S)
    if not m:
        return ["frontmatter 不闭合（找不到第二个 --- 行）"], ""
    fm = m.group(1)
    if "\r" in fm:
        problems.append("frontmatter 含 CRLF 行尾（发行版统一 LF；.gitattributes 已配 eol=lf）")
    if not re.search(r"^name:\s*[a-z0-9]+(-[a-z0-9]+)*\s*$", fm, re.M):
        problems.append("name 缺失或非 kebab-case（须匹配 ^[a-z0-9]+(-[a-z0-9]+)*$）")
    else:
        name = re.search(r"^name:\s*(\S+)\s*$", fm, re.M).group(1)
        if name != ROOT.name:
            problems.append(f"name={name!r} 与父目录 {ROOT.name!r} 不一致（规范硬规则）")
    if re.search(r"^description:\s*[|>]", fm, re.M):
        block = re.search(r"^description:\s*[|>][-+]?\s*\n((?:.*\n?)*?)(?=^\S|\Z)", fm, re.M)
        if not (block and block.group(1).strip()):
            problems.append("description 块标量正文为空或**顶格未缩进**（= 非法 YAML，历史事故类型）")
    elif not re.search(r"^description:\s*\S", fm, re.M):
        problems.append("description 字段缺失")
    try:
        import yaml
    except ImportError:
        return problems, ("（结构启发式通过；未装 PyYAML，跳过严格复核）" if not problems else "")
    try:
        data = yaml.safe_load(fm)
        if not isinstance(data, dict):
            problems.append("frontmatter 不是 YAML 映射（严格解析）")
        else:
            desc = str(data.get("description") or "")
            if not desc:
                problems.append("description 缺失（严格解析）")
            elif len(desc) > 1024:
                problems.append(f"description {len(desc)} 字符 > 1024 硬上限")
            elif not problems:
                return problems, f"严格解析通过（description {len(desc)} 字符）"
    except Exception as e:
        problems.append(f"严格 YAML 解析失败：{e}")
    return problems, ""


def strip_jsonc(text):
    """剥掉 JSON 里的 // 行注释（字符串感知：URL 里的 // 不受影响）。"""
    out, i, n, in_str, esc = [], 0, len(text), False, False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def dig(d, path):
    cur = d
    for k in path.split("."):
        if isinstance(cur, dict) and k in cur:
            cur = cur[k]
        else:
            return "<缺失>"
    return cur


def main():
    md = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    # ① frontmatter YAML 闸门（发布前必过；2026-10 顶格事故的机械防线）
    fm_problems, fm_info = verify_frontmatter(md)
    if fm_problems:
        print("✗ SKILL.md frontmatter 未通过 YAML 闸门：")
        for p in fm_problems:
            print("   -", p)
        sys.exit(1)
    print(f"✓ frontmatter YAML 闸门通过：{fm_info}")
    # ② config 样例 vs config.json 字段比对
    cfg_path = ROOT / "config.json"
    if not cfg_path.exists():
        print("（未找到 config.json，跳过字段比对——用内置默认或 config.example.json 的部署属正常）")
        return
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    m = re.search(r"```json\n(.*?)```", md, re.S)
    if not m:
        print("✗ SKILL.md 未找到 config 样例代码块（```json ... ```）")
        sys.exit(1)
    try:
        sample = json.loads(strip_jsonc(m.group(1)))
    except Exception as e:
        print(f"✗ SKILL.md config 样例解析失败：{e}")
        sys.exit(1)

    bad = []
    for key in KEYS:
        a, b = dig(sample, key), dig(cfg, key)
        if a != b:
            bad.append(f"{key}: 文档样例={a!r}  实际 config={b!r}")
    if bad:
        print(f"✗ 文档与 config 漂移 {len(bad)} 处：")
        for line in bad:
            print("   -", line)
        print("（修 SKILL.md 样例使其与 config.json 一致，或反向修正 config）")
        sys.exit(1)
    print(f"✓ 文档无漂移：{len(KEYS)} 个关键字段与 config.json 一致")


if __name__ == "__main__":
    main()
