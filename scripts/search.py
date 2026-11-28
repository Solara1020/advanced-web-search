#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多引擎搜索编排：按 config 引擎优先级逐级降级，跨引擎合并去重，共识检测/广告过滤/时间过滤/缓存可选。

用法:
  python search.py "查询词"                    # auto：config.engine_priority 顺序
  python search.py "查询词" --engine tavily,bing_html   # 指定引擎（按序）
  python search.py "查询词" --count 20 --rerank          # 结果按查询相关度重排（DMXAPI向量）
  python search.py "查询词" --cross-verify 3 --engine bing_html,baidu_html,zhipu   # 共识检测
  python search.py "查询词" --days 7 --engine zhipu      # 原生时间过滤（zhipu/tavily 支持）
  python search.py "查询词" --deadline 10     # 首个引擎成功后再等 10s 就放弃慢引擎
  python search.py "查询词" --no-merge        # 关闭"同事件转载折叠"（默认开）
  python search.py "查询词" --no-ads           # 丢弃疑似招生广告/软文（默认只打标下沉）
  python search.py "查询词" --no-cache         # 跳过查询缓存（默认 TTL 6h，命中标 cache 字段）
  python search.py "查询词" --embed                      # 结果附加向量（供后续聚类/去重）
输出: JSON {run_id, query, engine_used, items:[{title,url,snippet,engine,engines,consensus,ad_suspect,
           other_sources,date_source}], relevant_count, warning, cross_verify, time_filter, ad_filter,
           quality_notes, cache, rescued_via, elapsed_ms, skipped}
       运行日志默认写用户级数据目录 runs_YYYYMM.jsonl（config.log_runs.dir 可改；enabled=false 可关）。
依赖: engines.py + common.py + cache.py（requests/bs4；sqlite3 为标准库）
"""
import argparse
import json
import re
import sys
import time
import uuid

from common import (load_config, normalize_url, resolve_context, sanitize_text,
                    setup_stdio, user_data_dir, SKILL_VERSION)
import engines

# 免 key 引擎（成本护栏默认池）。firecrawl 免 key 可用，但每月 1000 credits，仍归免费层。
FREE_ENGINES = ("baidu_html", "firecrawl", "bing_html", "ddg_html")


def make_run_id():
    """每次搜索一个运行标识：便于"这份结果有问题"时按 run_id 回查运行日志定位。"""
    return time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]


def _append_jsonl(path, row):
    """单行 JSONL 原子追加：一次 os.write + O_APPEND，避免多进程 f.write 交错。

    Windows 需 O_BINARY 防止换行转换；O_APPEND 保证每次写落到 EOF。
    仍不保证跨平台绝对原子（超长行/网络盘），但比 TextIOWrapper 的多次写更稳。
    """
    import os
    line = json.dumps(row, ensure_ascii=False) + "\n"
    data = line.encode("utf-8")
    flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_BINARY", 0)
    fd = os.open(str(path), flags, 0o644)
    try:
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            view = view[n:]
    finally:
        os.close(fd)


def write_run_log(run_id, result, config, elapsed_ms, kind="search"):
    """运行日志（默认开，`config.log_runs.enabled=false` 关闭）：JSONL 追加到用户级数据目录的
    `runs_YYYYMM.jsonl`（config.log_runs.dir 可指到任意位置，如 skill 根 logs/）。
    只记元信息（run_id/上下文/查询/引擎/过滤统计/耗时），不记密钥与正文；
    **任何失败静默**（日志绝不能影响搜索）。"""
    cfg = (config or {}).get("log_runs") or {}
    if cfg.get("enabled") is False:
        return
    try:
        from datetime import datetime
        from pathlib import Path
        d = Path(cfg.get("dir") or (user_data_dir() / "logs"))
        d.mkdir(parents=True, exist_ok=True)
        now = datetime.now().astimezone()
        row = {
            "schema_version": 2, "kind": kind, "version": SKILL_VERSION,
            "run_id": run_id,
            "trace_id": result.get("trace_id"),
            "task_id": result.get("task_id"),
            "actor": result.get("actor"),
            "attempt": result.get("attempt"),
            "parent_run_id": result.get("parent_run_id"),
            "ts": now.strftime("%Y-%m-%d %H:%M:%S"),
            "ts_iso": now.isoformat(timespec="seconds"),
            "query": result.get("query"),
            "engine_used": result.get("engine_used"),
            "served_by": result.get("served_by"),
            "route": result.get("route"),
            "unit": result.get("unit") or "results",
            "total": result.get("total"),
            "relevant_count": result.get("relevant_count"),
            "node_relevant_total": result.get("node_relevant_total"),
            "warning": bool(result.get("warning")),
            "ad_flagged": (result.get("ad_filter") or {}).get("flagged"),
            "cache_hit": (result.get("cache") or {}).get("hit"),
            "origin_run_id": result.get("origin_run_id"),
            "rescued_via": result.get("rescued_via"),
            "quality_notes": len(result.get("quality_notes") or []),
            "elapsed_ms": elapsed_ms,
            "skipped": result.get("skipped"),
        }
        if kind == "deep_search":
            row["nodes"] = result.get("nodes")
        _append_jsonl(d / f"runs_{now.strftime('%Y%m')}.jsonl", row)
    except Exception:
        pass


_DATE_RE = re.compile(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})")


def annotate_date_source(items):
    """日期来源标注（不强求口径）：结构字段（引擎给的 publish_date）→ structured；
    标题/摘要里能正则蹭到 → snippet + date_text；**没有就不标、不单独花功夫去查**（用户 2026-10-01 口径）。"""
    for it in items:
        if it.get("publish_date"):
            it["date_source"] = "structured"
            continue
        m = _DATE_RE.search((it.get("title") or "") + " " + (it.get("snippet") or ""))
        if m:
            it["date_source"] = "snippet"
            it["date_text"] = m.group(0)
    return items


def collapse_duplicates(items, threshold=0.85):
    """标题模糊去重合并：同事件多站转载折叠为「代表条目 + other_sources」。
    代表取排序最前者；合并进来的转载记入 other_sources[{engine,url,title}]；广告标记向下继承（若成员已标）。
    只对标题长度 >=8 的条目生效；阈值越高越保守（默认 0.85，可 config.dedupe.title_threshold 调）。"""
    reps, out = [], []
    for it in items:
        title = (it.get("title") or "").strip()
        placed = False
        if len(title) >= 8:
            for rep in reps:
                if abs(len(rep.get("title") or "") - len(title)) > 20:
                    continue
                if _title_sim(title, rep.get("title") or "") >= threshold:
                    rep.setdefault("other_sources", []).append(
                        {"engine": it.get("engine"), "url": it.get("url"), "title": title[:80]})
                    if it.get("ad_suspect"):
                        rep["ad_suspect"] = True
                        rep["ad_signals"] = sorted(set((rep.get("ad_signals") or []) + (it.get("ad_signals") or [])))
                    if it.get("ad_hits"):
                        rep["ad_hits"] = sorted(set((rep.get("ad_hits") or []) + it["ad_hits"]))[:5]
                    placed = True
                    break
        if not placed:
            reps.append(it)
            out.append(it)
    return out


def _safe_call(fn):
    try:
        return fn()
    except Exception as e:
        return e


def _sanitize_items(items):
    """清掉引擎结果里的私用区字符（中文站图标字体常用 U+E000–U+F8FF）。
    不清的话 Windows GBK 控制台 print 会直接 UnicodeEncodeError 终止进程。"""
    for it in items:
        for k in ("title", "snippet"):
            v = it.get(k)
            if isinstance(v, str):
                it[k] = sanitize_text(v)
    return items


def _route_entry(name, status, ms=None, results=0, error=None, fallback=None):
    """一条引擎尝试记录：status=ok/empty/error/skipped/abandoned。"""
    row = {"engine": name, "status": status, "results": int(results or 0)}
    if ms is not None:
        row["ms"] = int(ms)
    if error:
        row["error"] = str(error)[:160]
    if fallback:
        row["fallback"] = fallback
    return row


def annotate_route(route, items):
    """把最终结果按引擎归因：kept=最终保留条数，relevant=其中 high 条数。
    这样能看出“某引擎返回了 10 条，但一条都没用上”的真实情况。"""
    stats = {}
    for it in items:
        for e in (it.get("engines") or [it.get("engine")]):
            if not e:
                continue
            d = stats.setdefault(e, {"kept": 0, "relevant": 0})
            d["kept"] += 1
            if it.get("relevance") == "high":
                d["relevant"] += 1
    for r in route:
        s = stats.get(r.get("engine"), {})
        r["kept"] = s.get("kept", 0)
        r["relevant"] = s.get("relevant", 0)
    return route


def _emit_json(payload, out_path=None):
    """统一输出：默认 stdout；--out 直接写 UTF-8（无 BOM）文件——
    避开 PowerShell 管道默认 UTF-16/BOM 导致下游 json.load 读不了的问题。"""
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if out_path and out_path != "-":
        from pathlib import Path
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:  # 无 BOM + 固定 LF
            f.write(text)
        print(f"已写入 {p}（UTF-8 无 BOM）", file=sys.stderr)
    else:
        print(text)


def _run_engines_parallel(jobs, deadline=None):
    """daemon 线程并发执行 jobs=[(name, callable)] → (结果字典, 被放弃引擎列表, 耗时ms字典)。

    deadline（秒，0/None=关）：**首个成功结果出现后**再等 N 秒，到点放弃剩余引擎（治慢引擎拖尾）。
    用 daemon 线程而非 ThreadPoolExecutor：被放弃的慢引擎不会阻塞进程退出（否则 deadline 形同虚设）。"""
    import queue
    import threading
    q = queue.Queue()

    def worker(n, f):
        t0 = time.time()
        res = _safe_call(f)
        q.put((n, res, int((time.time() - t0) * 1000)))

    for name, fn in jobs:
        threading.Thread(target=worker, args=(name, fn), daemon=True).start()
    got, timings, first_ok_at, abandoned = {}, {}, None, []
    while len(got) < len(jobs):
        if first_ok_at and deadline and (time.time() - first_ok_at) > deadline:
            abandoned = [n for n, _ in jobs if n not in got]
            break
        wait = 0.2
        if first_ok_at and deadline:
            wait = max(0.05, deadline - (time.time() - first_ok_at))
        try:
            n, res, ms = q.get(timeout=wait)
        except queue.Empty:
            continue
        got[n] = res
        timings[n] = ms
        if isinstance(res, list) and res and first_ok_at is None:
            first_ok_at = time.time()
    return got, abandoned, timings



def relevance_gate(items, query, min_overlap=1):
    """相关性守门：标题+摘要与查询的字符级重叠不足则剔除。
    治"猜你想搜"推荐卡/离题垃圾（bing 实测踩坑）。中文按 2 字滑窗，英文按词。"""
    q = query.replace('"', "").replace("'", "")
    q_cn = set(q[i:i+2] for i in range(len(q) - 1) if "一" <= q[i] <= "鿿")
    q_en = set(w.lower() for w in re.findall(r"[a-zA-Z]{3,}", q))
    if not q_cn and not q_en:
        return items
    out = []
    for it in items:
        text = it.get("title", "") + " " + it.get("snippet", "")
        t_cn = set(text[i:i+2] for i in range(len(text) - 1) if "一" <= text[i] <= "鿿")
        t_en = set(w.lower() for w in re.findall(r"[a-zA-Z]{3,}", text))
        ov = len(q_cn & t_cn) + len(q_en & t_en)
        if ov >= min_overlap:
            out.append(it)
    return out or items  # 全被剔则保守放行原列表（防误杀清空）


_ZH_STOP = set("的了是在我有和就都不人都一上也说到要去看会着自己这吗呢吧啊呀哦么与或及对为从被把让使跟关于由于因此所以但是然而而且并且不过如果虽然这个那个以及还是还是".split())
_EN_STOP = {"the", "a", "an", "of", "in", "on", "for", "and", "or", "to", "is", "are", "was",
            "were", "be", "been", "being", "with", "by", "at", "from", "as", "that", "this",
            "it", "its", "their", "our", "your", "not", "no", "can", "could", "will", "would",
            "should", "may", "might", "do", "does", "did", "have", "has", "had", "how",
            "what", "when", "where", "who", "which", "why", "about", "into", "over", "after",
            "before", "between", "more", "most", "other", "some", "such", "only", "also",
            "than", "then", "them", "they", "there", "these", "those"}


def _terms(text):
    """jieba 实词提取：去停用词/单字/纯符号，返回小写集合。jieba 不可用时返回 None。"""
    try:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            import jieba
        jieba.setLogLevel(60)  # 静默 "Building prefix dict" 日志
    except ImportError:
        return None
    out = set()
    for w in jieba.lcut(text):
        w = w.strip().lower()
        if len(w) < 2 or w in _ZH_STOP or w in _EN_STOP:
            continue
        if not re.search(r"[一-鿿a-zA-Z0-9]", w):
            continue
        out.add(w)
    return out


def _hit_count(q_terms, t_terms):
    """子串级匹配计数：词 a 命中 b 当 a⊂b 或 b⊂a（治分词边界差：重庆市↔重庆）。"""
    return sum(1 for a in q_terms if any(a in b or b in a for b in t_terms))


def relevance_grade(items, query, threshold=0.5):
    """相关性分档：查询实词在结果（标题+摘要）中的覆盖率 >= threshold 记 high，否则 low。
    返回 (items, relevant_count, warning)。不改排序只打标；warning 零相关时非空。"""
    q_terms = _terms(query)
    if not q_terms:  # jieba 缺失或查询全是虚词 → 跳过分档
        return items, None, None
    for it in items:
        t = _terms(it.get("title", "") + " " + it.get("snippet", ""))
        cov = _hit_count(q_terms, t) / len(q_terms)
        it["relevance"] = "high" if cov >= threshold else "low"
        it["term_cov"] = round(cov, 2)
    rc = sum(1 for it in items if it["relevance"] == "high")
    warning = (f"0/{len(items)} 条结果含查询实词（{sorted(q_terms)[:10]}）"
               f"——可能搜索词不佳或引擎离题，建议换词/换引擎/--fuse 多引擎") if items and rc == 0 else None
    return items, rc, warning

def rrf_merge(list_of_items, k=60):
    """Reciprocal Rank Fusion：多引擎排名融合（Elasticsearch 同款算法）。
    score = Σ 1/(k+rank)，跨引擎重复结果自然加权靠前，单引擎噪音被稀释。
    同时记录每条结果被哪些引擎命中（engines 列表）——--cross-verify 共识检测的数据基础。"""
    scores, items, engs = {}, {}, {}
    for lst in list_of_items:
        for rank, it in enumerate(lst, 1):
            key = normalize_url(it.get("url", ""))
            if not key:
                continue
            scores[key] = scores.get(key, 0) + 1 / (k + rank)
            items.setdefault(key, it)
            bucket = engs.setdefault(key, [])
            e = it.get("engine")
            if e and e not in bucket:
                bucket.append(e)
    out = []
    for key, sc in sorted(scores.items(), key=lambda x: -x[1]):
        it = dict(items[key])
        it["rrf"] = round(sc, 4)
        it["engines"] = engs.get(key, [])
        out.append(it)
    return out


# ---------- ⑥ 多引擎共识检测（--cross-verify） ----------

_NUM_TOKEN = re.compile(r"(?<![\d.])\d{2,}(?:\.\d+)?(?:%|万|亿|人|元|分|名|所|个|条|次)"
                        r"|(?<![\d.])\d{3,}(?![\d.])")


def _title_sim(a, b):
    """标题相似度：实词集合的包含度（治不同站点同一事件的转载标题差异）。"""
    if not a or not b:
        return 0.0
    ta, tb = _terms(a), _terms(b)
    if not ta or not tb:
        return 1.0 if a.strip() == b.strip() else 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def consensus_clusters(items, threshold=0.6):
    """共识聚类：URL 已由去重归并；再按标题实词包含度 >= threshold 把"同一事件的不同转载"
    并成一组，组内引擎集合 = 该事实的独立来源数。返回 [[item,...], ...]。"""
    clusters = []
    for it in items:
        title = it.get("title", "")
        placed = False
        for cl in clusters:
            if any(_title_sim(title, o.get("title", "")) >= threshold for o in cl):
                cl.append(it)
                placed = True
                break
        if not placed:
            clusters.append([it])
    return clusters


def consensus_annotate(items, threshold=0.6):
    """给每条结果打共识标签：consensus={n, engines, level}。
    level: high(>=3 家引擎)/mid(2 家)/single(仅 1 家孤证)。返回 (items, summary)。"""
    clusters = consensus_clusters(items, threshold)
    for cl in clusters:
        engs = []
        for it in cl:
            for e in it.get("engines") or [it.get("engine")]:
                if e and e not in engs:
                    engs.append(e)
        n = len(engs)
        level = "high" if n >= 3 else ("mid" if n == 2 else "single")
        for it in cl:
            it["consensus"] = {"n": n, "engines": engs, "level": level}
            it["engines"] = engs
    summary = {"clusters": len(clusters),
               "high": sum(1 for cl in clusters if len({e for it in cl for e in (it.get("engines") or [])}) >= 3),
               "mid": sum(1 for cl in clusters if len({e for it in cl for e in (it.get("engines") or [])}) == 2),
               "single": sum(1 for cl in clusters if len({e for it in cl for e in (it.get("engines") or [])}) <= 1)}
    return items, summary


def number_consensus(items, min_engines=2, top=8):
    """跨引擎数字共识：同一数字被 >= min_engines 家引擎的结果提到 → 高可信数据点。
    治"分数线/人数/时间"这类关键数字只出现在单一来源（可能是旧数据/编造）的问题。
    ⚠️ 只做"出现频次"统计，不代表数字正确——不同来源可能集体引用同一错误源。"""
    agg = {}
    for it in items:
        text = it.get("title", "") + " " + it.get("snippet", "")
        engs = [e for e in (it.get("engines") or [it.get("engine")]) if e]
        for tok in set(_NUM_TOKEN.findall(text)):
            d = agg.setdefault(tok, {"value": tok, "engines": set(), "sample": ""})
            d["engines"].update(engs)
            if not d["sample"]:
                d["sample"] = text[:100]
    out = [{"value": v["value"], "n": len(v["engines"]), "engines": sorted(v["engines"]),
            "sample": v["sample"]} for v in agg.values() if len(v["engines"]) >= min_engines]
    out.sort(key=lambda x: (-x["n"], -len(x["value"])))
    return out[:top]


# ---------- ⑫ 广告/软文过滤 ----------

# 三组信号，命中 >=2 组才判疑似（保精确率，防误杀正常内容）
AD_MARKETING = ("立即咨询", "在线咨询", "点击咨询", "免费领取", "限时", "名额有限", "扫码",
                "加微信", "一对一", "报名入口", "免费试听", "预约试听", "专家指导",
                "志愿填报服务", "冲刺班", "冲刺", "复读班", "辅导班", "补习班", "提分技巧",
                "提分", "全托", "集训", "押题", "报名通道", "咨询老师", "招生老师", "速看", "必看")
AD_STRONG = ("包过", "保过", "保录取", "包录取", "内部指标", "提前查分", "改分",
             "包上本科", "签约保", "不过退款", "ensure admission")
# 机构品牌：命中即算"机构特征"信号（与营销话术组合才判，避免误杀提及品牌的新闻）
AD_BRANDS = ("新东方", "学而思", "猿辅导", "作业帮", "高途", "掌门", "精锐", "龙文",
             "卓越教育", "巨人教育", "精华学校", "昂立", "文都", "海文", "启航考研",
             "学大教育", "京翰", "优能", "领航教育", "新概念教育")
AD_CONTACT_RE = re.compile(
    r"(?:微信|QQ|扣扣|电话|热线|手机)\s*[:：]?\s*[\d\-]{5,}"
    r"|(?<!\d)1[3-9]\d{9}(?!\d)"
    r"|(?<!\d)0\d{2,3}[-\s]?\d{7,8}(?!\d)")
AD_PRICE_RE = re.compile(r"学费|费用|多少钱|收费标准|价格|优惠|折扣|分期|报名费")
AD_BRAND_RE = re.compile(r"[-_|·—]\s*[\u4e00-\u9fa5A-Za-z]{2,10}"
                         r"(?:教育|培训|辅导|网校|学习网|招生网|信息网|考试网|升学网|家教)\s*$")
AD_DOMAIN_HINT = re.compile(r"(peixun|zhaosheng|jiaoyu|kaoshi|xuexi|fudao|shengxue|zhiyuan|baoming)")
# 新闻性表述：稿件在"报道"广告现象（而非本身是广告）——无联系方式时据此免判
AD_NEWS_RE = re.compile(r"记者|报道|调查|回应|表示|称|提醒|警惕|辟谣|曝光|查处|整治|评论|时评")
# 权威站点：命中即豁免（连"价格/联系方式"都不会被当广告证据）
AD_AUTHORITATIVE = ("gov.cn", "edu.cn", ".edu", "chsi.com.cn", "cqksy.cn", "cqzk.com.cn",
                    "moe.gov.cn", "xinhuanet.com", "people.com.cn", "thepaper.cn",
                    "zhihu.com", "wikipedia.org")


def ad_filter(items, config, drop=False):
    """软文/招生广告识别：多信号打分 + 可审计标注（ad_suspect/ad_signals/ad_hits）。

    设计原则（2026-09-27 实测调优）：
    - **只打标不静默删**（默认）：命中项排到最后并附命中理由，人工可复核；--no-ads 才丢弃。
    - **多信号才判**（默认 >=2 组）：单一信号误杀率高（"学费"在高校官网正常、"电话"在
      政务公告正常）。
    - **权威站直接豁免**：gov.cn/edu.cn/chsi.com.cn（阳光高考）/cqksy.cn（重庆考试院）等。
      实测教训：阳光高考那篇《重庆：高考冲刺班1小时400元 老师称或适得其反》同时含
      "冲刺班/一对一/辅导班"与"400元"，纯关键词法必误杀——权威站白名单是必需的一层。
    - **新闻性表述软化**：含 记者/报道/称/提醒 等且无"联系方式"信号时不判（防把报道
      广告现象的稿件当广告）；但"包过/保录取"类违规承诺不受此软化保护。
    - 信号组：营销话术 / 违规承诺（包过类）/ 联系方式 / 价格费用 / 机构品牌特征
      （标题尾 "—XX教育" 或域名含 peixun·zhaosheng·zhiyuan 等拼音）。
    """
    cfg = config.get("ad_filter") or {}
    if cfg.get("enabled") is False:
        return items, {"enabled": False}
    kws = list(AD_MARKETING) + list(cfg.get("keywords") or [])
    strong = list(AD_STRONG) + list(cfg.get("strong_keywords") or [])
    brands = list(AD_BRANDS) + list(cfg.get("brand_keywords") or [])
    white = list(AD_AUTHORITATIVE) + list(cfg.get("whitelist_domains") or [])
    min_signals = int(cfg.get("min_signals", 2))

    flagged, kept = 0, []
    for it in items:
        url = it.get("url", "") or ""
        if any(w in url for w in white):
            kept.append(it)
            continue
        text = (it.get("title", "") or "") + " " + (it.get("snippet", "") or "")
        signals, hits = [], []
        m_hits = [k for k in kws if k in text]
        if m_hits:
            signals.append("营销话术")
            hits.extend(m_hits[:3])
        s_hits = [k for k in strong if k in text]
        if s_hits:
            signals.append("违规承诺")
            hits.extend(s_hits[:2])
        if AD_CONTACT_RE.search(text):
            signals.append("联系方式")
        if AD_PRICE_RE.search(text):
            signals.append("价格费用")
        if AD_BRAND_RE.search(it.get("title", "") or "") or AD_DOMAIN_HINT.search(url):
            signals.append("机构特征")
        b_hits = [b for b in brands if b in text]
        if b_hits:
            signals.append("机构品牌")
            hits.extend(b_hits[:2])
        news_like = bool(AD_NEWS_RE.search(text)) and "联系方式" not in signals
        should_flag = ("违规承诺" in signals) or (len(signals) >= min_signals and not news_like)
        if should_flag:
            it["ad_suspect"] = True
            it["ad_signals"] = signals
            it["ad_hits"] = hits
            flagged += 1
            if drop:
                continue
        kept.append(it)
    # 命中项稳定下沉到末尾（不打乱组内相对顺序）
    kept.sort(key=lambda it: bool(it.get("ad_suspect")))
    stats = {"flagged": flagged, "dropped": bool(drop), "total": len(items)}
    return kept, stats


def domain_concentration(items, query="", min_items=4, ratio=0.7):
    """单一域名占榜检测（**按引擎分组**）：某引擎返回结果里单一域名占比 >=ratio 时给提示。
    实测案例（2026-09-27）：bing 对"重庆高考报名时间"整个首页返回单一 SEO 农场站
    （www.ditu.me 地图迷），"重庆 高考冲刺班 提分"同样整页 farm——relevance_gate 拦不住
    （标题含"重庆"即算相关）。若在合池结果上算集中度会被多引擎稀释掉，必须按引擎分组看。
    只对"仅此一家引擎命中"的条目分组（跨引擎命中的说明不是单一引擎排序问题）。**只提示不删**。
    `site:`/`inurl:` 这类限定域查询本来就该单域名，不告警（2026-11-22 用户反馈）。"""
    q = (query or "").lower()
    if "site:" in q or "inurl:" in q or "domain:" in q:
        return []
    from urllib.parse import urlparse
    by_engine = {}
    for it in items:
        engs = it.get("engines") or ([it.get("engine")] if it.get("engine") else [])
        if len(engs) != 1:
            continue
        by_engine.setdefault(engs[0], []).append(it)
    notes = []
    for eng, lst in by_engine.items():
        if len(lst) < min_items:
            continue
        counts = {}
        for it in lst:
            try:
                dom = urlparse(it.get("url", "")).netloc
            except Exception:
                continue
            counts[dom] = counts.get(dom, 0) + 1
        if not counts:
            continue
        dom, n = max(counts.items(), key=lambda x: x[1])
        if n / len(lst) >= ratio:
            notes.append(f"{eng} 结果被单一域名占榜：{dom} 占 {n}/{len(lst)} 条——疑似该引擎排序"
                         f"被 SEO 农场污染，本次建议不看该引擎结果，或换查询说法/换引擎复核")
    return notes


def fetch_all_fused(query, order, count, timeout, config, fuse_n, days=None, deadline=None,
                    trace=None, fallback=None):
    """并发取前 fuse_n 个可用引擎，RRF 融合（互相纠偏，单引擎垃圾被稀释）。
    deadline：首个引擎成功后最多再等 N 秒（0/None=关）——治慢引擎拖尾。
    trace：可选的链路记录列表（每引擎一条 status/ms/results/error）；fallback 标记本轮动机。"""
    usable = [n for n in order if n in engines.ENGINES][:fuse_n]
    jobs = [(n, (lambda n=n: _call_engine(n, query, count, timeout, config, days))) for n in usable]
    got, abandoned, timings = _run_engines_parallel(jobs, deadline=deadline)
    lists, used, skipped = [], [], []
    for n, res in got.items():
        if isinstance(res, Exception):
            if isinstance(res, KeyError):
                skipped.append(f"{n}: 缺 key（{res}）")
            else:
                skipped.append(f"{n}: {type(res).__name__} {str(res)[:80]}")
        elif res:
            used.append(n)
            res = _sanitize_items(res)
            for it in res:
                it["engine"] = n
            lists.append(res)
        else:
            skipped.append(f"{n}: 零结果")
    for n in abandoned:
        skipped.append(f"{n}: 首引擎成功后 {deadline}s 未返回（deadline 放弃等待）")
    if trace is not None:
        for n in usable:
            if n not in got:
                trace.append(_route_entry(n, "abandoned", None, 0,
                                          f"{deadline}s deadline", fallback))
                continue
            res, ms = got[n], timings.get(n)
            if isinstance(res, Exception):
                if isinstance(res, KeyError):
                    trace.append(_route_entry(n, "skipped", ms, 0, f"缺 key（{res}）", fallback))
                else:
                    trace.append(_route_entry(n, "error", ms, 0,
                                              f"{type(res).__name__} {str(res)[:120]}", fallback))
            elif res:
                trace.append(_route_entry(n, "ok", ms, len(res), None, fallback))
            else:
                trace.append(_route_entry(n, "empty", ms, 0, None, fallback))
    merged = rrf_merge(lists)
    return merged, used, skipped


def _call_engine(name, query, count, timeout, config, days=None):
    """统一引擎调用入口：--days 只传给原生支持的引擎（名单外强传会 TypeError）。
    用 daemon 线程加**单引擎硬上限**（timeout+1s）：requests 的 timeout 是单次 socket
    操作上限，不是总时长；Bing 这类慢响应仍可能拖到 20s+。硬上限保证一个引擎不会
    独占整轮搜索（借鉴 dsh-grok-search 的 per-provider budget）。"""
    import threading
    fn = engines.ENGINES[name]
    # 网络 API 引擎给更宽下限（免 key Firecrawl 冷启动实测 9-16s；wiki MCP 波动 6-30s）
    if name in ("firecrawl", "exa", "tinyfish"):
        timeout = max(timeout, 20)
    elif name == "wiki":
        timeout = max(timeout, 30)
    box = {}

    def run():
        try:
            if days and name in engines.TIME_CAPABLE:
                box["v"] = fn(query, count=count, timeout=timeout, config=config, days=days)
            else:
                box["v"] = fn(query, count=count, timeout=timeout, config=config)
        except Exception as e:
            box["e"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout + 1)
    if t.is_alive():
        raise TimeoutError(f"{name} 超过 {timeout + 1}s 未返回（单引擎硬上限）")
    if "e" in box:
        raise box["e"]
    return box.get("v") or []


def fetch_all(query, order, count, timeout, config, days=None, trace=None, fallback=None):
    merged, used, skipped = [], [], []
    for name in order:
        fn = engines.ENGINES.get(name)
        if not fn:
            skipped.append(f"{name}: 未知引擎")
            if trace is not None:
                trace.append(_route_entry(name, "skipped", 0, 0, "未知引擎", fallback))
            continue
        t0 = time.time()
        try:
            items = _call_engine(name, query, count, timeout, config, days)
            ms = int((time.time() - t0) * 1000)
            if not items:
                skipped.append(f"{name}: 零结果或解析失败")
                if trace is not None:
                    trace.append(_route_entry(name, "empty", ms, 0, None, fallback))
                continue
            used.append(name)
            items = _sanitize_items(items)
            for it in items:
                it["engine"] = name
                merged.append(it)
            if trace is not None:
                trace.append(_route_entry(name, "ok", ms, len(items), None, fallback))
        except KeyError as e:
            ms = int((time.time() - t0) * 1000)
            skipped.append(f"{name}: 缺 key（{e}）")
            if trace is not None:
                trace.append(_route_entry(name, "skipped", ms, 0, f"缺 key（{e}）", fallback))
        except Exception as e:
            ms = int((time.time() - t0) * 1000)
            skipped.append(f"{name}: {type(e).__name__} {str(e)[:100]}")
            if trace is not None:
                trace.append(_route_entry(name, "error", ms, 0,
                                          f"{type(e).__name__} {str(e)[:120]}", fallback))
    return merged, used, skipped


def dedupe(items):
    seen, out = set(), []
    for it in items:
        key = normalize_url(it.get("url", ""))
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        out.append(it)
    return out


def rescore(items, pref_domains):
    if not pref_domains:
        return items
    return sorted(items, key=lambda it: not any(d in it.get("url", "") for d in pref_domains))


def main():
    setup_stdio()
    ap = argparse.ArgumentParser(description="多引擎免key/API 联网搜索")
    ap.add_argument("query")
    ap.add_argument("--engine", default="auto", help="逗号分隔引擎名或 auto")
    ap.add_argument("--count", type=int, default=None)
    ap.add_argument("--rerank", action="store_true", help="按查询相关度重排（DMXAPI /v1/rerank 真端点，失败自动回退余弦）")
    ap.add_argument("--read", type=int, default=0, metavar="N", help="深读前N条结果正文（默认0=只给摘要）")
    ap.add_argument("--fuse", type=int, default=0, metavar="N", help="并发前N个可用引擎做RRF融合排序（推荐2-3，默认0=首个成功即停）")
    ap.add_argument("--cross-verify", nargs="?", const=0, type=int, default=None, metavar="N",
                    help="多引擎共识检测：并发 N 个引擎（N 省略时取 config.cross_verify.engines，默认3），"
                         "标注每条结果是「几家引擎共同命中」（consensus.level: high/mid/single）+ 跨引擎数字共识。"
                         "注意：默认池前3个含付费引擎，省钱请配 --engine bing_html,baidu_html,zhipu")
    ap.add_argument("--no-ads", action="store_true", help="丢弃疑似招生广告/软文（默认只打标下沉，不删）")
    ap.add_argument("--days", type=int, default=None, metavar="N",
                    help="只看最近 N 天：zhipu/tavily 走引擎原生时间过滤，不支持的原生过滤的引擎如实标注"
                         "（HTML 引擎没有该能力，不伪装——别拿 --days 当硬保证）")
    ap.add_argument("--no-cache", action="store_true", help="跳过查询缓存（默认开，TTL 6h；时效敏感查询用）")
    ap.add_argument("--deadline", type=int, default=None, metavar="S",
                    help="并发搜索时，首个引擎成功后再等 S 秒即放弃剩余慢引擎（默认取 config.deadline_seconds，0=关）")
    ap.add_argument("--no-merge", action="store_true", help="关闭标题模糊去重合并（默认开：同事件多站转载折叠为一条+other_sources）")
    ap.add_argument("--embed", action="store_true", help="输出附加向量（默认关闭）")
    ap.add_argument("--strict", action="store_true", help="只保留相关性 high 的结果（默认全保留仅打标）")
    ap.add_argument("--out", metavar="PATH", help="JSON 直接写入文件（UTF-8 无 BOM），避开 PowerShell 管道编码问题；- 表示 stdout")
    ap.add_argument("--trace-id", help="调用方链路 ID（缺省=run_id；也可用 AWS_TRACE_ID）")
    ap.add_argument("--task-id", help="任务/会话 ID（缺省 null；也可用 AWS_TASK_ID）")
    ap.add_argument("--actor", help="发起方名称（缺省 unknown；也可用 AWS_ACTOR）")
    ap.add_argument("--attempt", type=int, help="第几次尝试，≥1（缺省 1；也可用 AWS_ATTEMPT）")
    ap.add_argument("--parent-run-id", help="重试时指向上一次 run_id（也可用 AWS_PARENT_RUN_ID）")
    ap.add_argument("--fail-on-empty", action="store_true",
                    help="最终 total=0 时 exit 3（默认 exit 0，失败信息仍在 JSON 里）")
    ap.add_argument("--no-relevance-rescue", action="store_true",
                    help="关闭「零相关自动换引擎重搜」（默认开：结果全部与查询不相关时换池内未试引擎有界重搜）")
    args = ap.parse_args()
    t0 = time.time()
    run_id = make_run_id()
    ctx = resolve_context(args.trace_id, args.task_id, args.actor, args.attempt,
                          args.parent_run_id, run_id)
    config = load_config()
    count = args.count or config.get("default_count", 10)
    timeout = config.get("timeout_seconds", 15)
    deadline = args.deadline if args.deadline is not None else int(config.get("deadline_seconds") or 0)
    deadline = deadline or None

    if args.engine and args.engine != "auto":
        order = [e.strip() for e in args.engine.split(",") if e.strip()]
    else:
        order = config.get("engine_priority") or ["bing_html", "ddg_html"]

    cv_cfg = config.get("cross_verify") or {}
    cv_n = None
    if args.cross_verify is not None:
        cv_n = args.cross_verify or int(cv_cfg.get("engines", 3))
        cv_n = max(cv_n, 2)  # 共识检测至少要比 2 家
    fuse_n = max(args.fuse or 0, cv_n or 0)

    # ---- 查询缓存（整结果级；命中直接回，省 paid 按次费 + 免重跑 --read/--rerank）----
    from cache import key as ckey, get as cget, put as cput
    cfg_fp = ckey(json.dumps({k: v for k, v in config.items() if k != "api_keys"},
                             sort_keys=True, ensure_ascii=False))
    ck = ckey("search", args.query, ",".join(order), count, fuse_n, cv_n,
              args.days, args.no_ads, args.rerank, args.embed, args.strict, args.read,
              args.no_merge, args.no_relevance_rescue, deadline, cfg_fp)
    if not args.no_cache:
        hit = cget(ck, config)
        if hit:
            payload, age_min = hit
            payload["origin_run_id"] = payload.get("run_id")
            payload["run_id"] = run_id
            payload.update(ctx)  # 本次调用方的上下文，而非缓存里旧 run 的上下文
            payload["cache"] = {"hit": True, "age_minutes": age_min}
            print(f"缓存命中（{age_min} 分钟前结果；--no-cache 强制重搜）", file=sys.stderr)
            write_run_log(run_id, payload, config, int((time.time() - t0) * 1000))
            _emit_json(payload, args.out)
            if args.fail_on_empty and not payload.get("total"):
                sys.exit(3)
            return

    time_filter = None
    if args.days:
        attempted = [n for n in order if n in engines.ENGINES]
        applied = [n for n in attempted if n in engines.TIME_CAPABLE]
        unsupported = [n for n in attempted if n not in engines.TIME_CAPABLE]
        time_filter = {"days": args.days, "applied": applied, "not_supported": unsupported}
        if not applied:
            print(f"⚠️ --days 被忽略：本轮引擎均不支持原生时间过滤（{attempted}）"
                  f"——建议 --engine zhipu 或 tavily", file=sys.stderr)

    route = []
    if fuse_n:
        merged, used, skipped = fetch_all_fused(args.query, order, count, timeout, config, fuse_n,
                                                days=args.days, deadline=deadline, trace=route)
    else:
        merged, used, skipped = fetch_all(args.query, order, count, timeout, config,
                                          days=args.days, trace=route)
    items = dedupe(merged)

    # ---- 空结果救援：初轮全空时换用尚未尝试的引擎有界重试一次 ----
    # 成本护栏：默认只换免 key 引擎；付费引擎必须显式配置 rescue.engines 或 rescue.allow_paid。
    rescued_via = None
    rescue_cfg = config.get("rescue") or {}
    if not items and rescue_cfg.get("enabled", True):
        tried = set(n for n in order if n in engines.ENGINES)
        if rescue_cfg.get("allow_paid"):
            rescue_engines = config.get("engine_priority") or []
        else:
            rescue_engines = rescue_cfg.get("engines") or FREE_ENGINES
        pool = [n for n in rescue_engines if n in engines.ENGINES and n not in tried]
        if pool:
            r_merged, r_used, r_skipped = fetch_all_fused(args.query, pool, count, timeout, config,
                                                          min(2, len(pool)), days=args.days,
                                                          deadline=deadline, trace=route,
                                                          fallback="empty")
            r_items = dedupe(r_merged)
            skipped.extend([f"rescue/{s}" for s in r_skipped])
            if r_items:
                items, rescued_via = r_items, r_used
                used = used + [n for n in r_used if n not in used]
                print(f"⚠️ 引擎池初轮全空，已救援：{r_used}", file=sys.stderr)
        else:
            skipped.append("rescue: 无未尝试的免 key 引擎可用（付费引擎需显式配置 rescue.engines）")

    blocked = config.get("block_domains") or []
    if blocked:
        items = [it for it in items if not any(b in it.get("url", "") for b in blocked)]
    items = relevance_gate(items, args.query)
    items, rel_count, rel_warn = relevance_grade(items, args.query)

    # ---- 零相关救援：整页离题（引擎抽风/查询被改写）时换池内未试引擎再搜一次 ----
    # 实测 2026-11-22：bing_html 对「无尽的拉格朗日 永恒风暴 舰船」整页返回「无」字词条，
    # 只给 warning 不换引擎，用户拿不到可用结果；baidu_html 同一查询正常。
    relevance_rescue = None
    rr_cfg = config.get("relevance_rescue") or {}
    if (rel_count == 0 and items and not args.no_relevance_rescue
            and rr_cfg.get("enabled", True)):
        tried = set(used) | {n for n in order if n in engines.ENGINES}
        # 默认只换免 key 引擎：用户显式 --engine bing_html 时不该被悄悄换成付费 API。
        # 想让救援走付费引擎，在 config.relevance_rescue.engines 里显式列出。
        rescue_engines = rr_cfg.get("engines") or FREE_ENGINES
        pool = [n for n in rescue_engines if n in engines.ENGINES and n not in tried]
        pool = pool[:max(1, int(rr_cfg.get("max_engines", 2)))]
        if pool:
            f_merged, f_used, f_skipped = fetch_all_fused(
                args.query, pool, count, timeout, config, min(2, len(pool)),
                days=args.days, deadline=deadline, trace=route, fallback="relevance")
            f_items = relevance_gate(dedupe(f_merged), args.query)
            f_items, f_count, f_warn = relevance_grade(f_items, args.query)
            skipped.extend([f"relevance-rescue/{s}" for s in f_skipped])
            relevance_rescue = {"reason": "原引擎 0 条相关", "tried": sorted(tried),
                                "via": f_used, "relevant_count": f_count,
                                "replaced": False}
            if f_items and (f_count or 0) > 0:
                items, rel_count, rel_warn = f_items, f_count, f_warn
                used = used + [n for n in f_used if n not in used]
                relevance_rescue["replaced"] = True
                print(f"⚠️ {sorted(tried)} 结果 0 条相关，已自动换用 {f_used} 重搜",
                      file=sys.stderr)
        else:
            skipped.append("relevance-rescue: 无未尝试的池内引擎可用")

    if args.strict and rel_count is not None:
        items = [it for it in items if it.get("relevance") == "high"]

    cv_summary, num_consensus = None, None
    if cv_n is not None:
        items, cv_summary = consensus_annotate(items, float(cv_cfg.get("title_overlap", 0.6)))
        num_consensus = number_consensus(items, int(cv_cfg.get("min_number_engines", 2)))
        cv_summary["number_consensus"] = num_consensus

    # ---- 标题模糊去重合并（共识统计之后做，不影响引擎计数）----
    merged_dupes = 0
    if not args.no_merge and (config.get("dedupe") or {}).get("enabled", True):
        before = len(items)
        items = collapse_duplicates(items, float((config.get("dedupe") or {}).get("title_threshold", 0.85)))
        merged_dupes = before - len(items)

    items, ad_stats = ad_filter(items, config, drop=args.no_ads)
    items = rescore(items, config.get("rescore_domains") or [])
    items = annotate_date_source(items)
    # 最终口径重算：去重/广告过滤/--strict 之后 relevant_count 不能大于 total（旧口径会）
    if rel_count is not None:
        items, rel_count, rel_warn = relevance_grade(items, args.query)
        if relevance_rescue and relevance_rescue.get("replaced"):
            relevance_rescue["relevant_count"] = rel_count  # 与最终 total 口径一致
    quality = domain_concentration(items, args.query)

    # 链路归因（放在所有过滤/去重/广告下沉之后）：每引擎最终贡献多少条、其中多少条 high；
    # served_by 回答“谁真正服务了这次查询”（与 engine_used=尝试过且返回过结果的引擎区分）。
    annotate_route(route, items)
    served_by = sorted({e for it in items
                        for e in (it.get("engines") or [it.get("engine")]) if e})

    if args.read:
        try:
            from read_page import read
            for it in items[:args.read]:
                try:
                    t, c, m = read(it["url"], config=config)
                    it["page_content"] = c[:4000]
                    it["read_method"] = m
                except Exception as e:
                    it["read_error"] = str(e)[:80]
        except Exception as e:
            skipped.append(f"read: {type(e).__name__} {str(e)[:80]}")

    if args.rerank or args.embed:
        try:
            from embed_results import annotate
            items, notes = annotate(items, query=args.query, config=config,
                                    do_rerank=args.rerank, do_embed=args.embed)
            skipped.extend(notes)
        except Exception as e:
            skipped.append(f"embed/rerank: {type(e).__name__} {str(e)[:100]}")

    result = {"run_id": run_id, **ctx, "query": args.query, "engine_used": used,
              "served_by": served_by,
              "total": len(items), "relevant_count": rel_count,
              "warning": rel_warn,
              "items": items, "route": route, "skipped": skipped}
    if rescued_via:
        result["rescued_via"] = rescued_via
    if relevance_rescue:
        result["relevance_rescue"] = relevance_rescue
    if cv_summary is not None:
        result["cross_verify"] = cv_summary
    result["ad_filter"] = ad_stats
    if merged_dupes:
        result["merged_duplicates"] = merged_dupes
    if time_filter:
        result["time_filter"] = time_filter
    if quality:
        result["quality_notes"] = quality
    from datetime import datetime
    result["elapsed_ms"] = int((time.time() - t0) * 1000)
    result["cache"] = {"hit": False, "stored_at": datetime.now().isoformat(timespec="seconds")}
    if not args.no_cache:
        cput(ck, result, config)
    write_run_log(run_id, result, config, result["elapsed_ms"])
    if rel_warn:
        print(f"⚠️ {rel_warn}", file=sys.stderr)
    for note in quality:
        print(f"⚠️ {note}", file=sys.stderr)
    if cv_summary:
        print(f"共识检测：high={cv_summary['high']} mid={cv_summary['mid']} "
              f"single(孤证)={cv_summary['single']} / 共 {cv_summary['clusters']} 组",
              file=sys.stderr)
    if ad_stats.get("flagged"):
        print(f"⚠️ 疑似招生广告/软文 {ad_stats['flagged']} 条"
              f"{'（已丢弃）' if ad_stats['dropped'] else '（已打标并下沉，复核 ad_signals）'}", file=sys.stderr)
    _emit_json(result, args.out)
    if args.fail_on_empty and not result.get("total"):
        sys.exit(3)


if __name__ == "__main__":
    main()
