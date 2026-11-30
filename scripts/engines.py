#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""多引擎搜索实现（两免key HTML + API/MCP 引擎）

引擎速查：
  bing_html    Bing 搜索 HTML（国内可达，自动 mkt=zh-CN）
  ddg_html     DuckDuckGo HTML（本机默认网络不可达，开梯子可用）
  baidu_html   百度搜索 HTML（国内；结构可能随改版失效，解析失败会还原返回）
  tavily       Tavily API（免费 1000 次/月；需 TAVILY_API_KEY；质量最高档）
  bailian      阿里百炼 WebSearch MCP（需 DASHSCOPE_API_KEY）
  enhanced_search  百炼 EnhancedSearch MCP（IQS 增强版，需 DASHSCOPE_API_KEY）
  zhipu        智谱 Web Search（search_std，0.01元/次；日常平价主力）
  zhipu_sogou  智谱 search_pro_sogou（0.05元/次；腾讯生态，按需）
  wiki         Wikimedia 百科词条（智谱 MCP broker，0.01元/次；单源非全网，按需）

注：sogou_html 已于 2026-09-29 移除（常态滑块验证码无法自动化，实测长期不可用）；
    搜狗识图同理移除（上传入口下线）。zhipu_sogou 是智谱 API 的搜狗索引档，与其无关。
统一返回: [{"title":.., "url":.., "snippet":..}] ；失败抛异常；缺 key 抛 KeyError。
依赖: requests + beautifulsoup4（均已装）。
"""
import json
import logging
import random
import re
import threading
import time
from urllib.parse import quote_plus, parse_qs, urlparse

import requests
from bs4 import BeautifulSoup

from common import (api_key, dashscope_key, headers, looks_blocked,
                    normalize_url, proxies_for)

# scrapling 默认 INFO 会往 stderr 打 "Fetched (200) ..."，在 PowerShell 里像报错；
# 只保留 WARNING 及以上（解析失败等真正需要看见的信息）。
logging.getLogger("scrapling").setLevel(logging.WARNING)


def _retry_after(resp, default=2.0):
    """解析 Retry-After（秒）；HTTP 日期格式不展开，按 default 处理。上限 10s。"""
    try:
        return min(max(float(resp.headers.get("Retry-After", "")), 0), 10.0)
    except Exception:
        return default


# 只对瞬时故障重试；403/404/401 这类确定性失败不重试，避免重复撞墙。
def _get(url, hdr=None, timeout=15, params=None, proxies=None):
    last = None
    for attempt in range(2):
        try:
            r = requests.get(url, headers=hdr or headers(), timeout=timeout,
                             params=params, proxies=proxies)
        except (requests.ConnectionError, requests.Timeout) as e:
            last = e
            if attempt == 0:
                time.sleep(1.0 + random.uniform(0.2, 0.8))
                continue
            raise
        if r.status_code == 429:
            last = RuntimeError(f"HTTP 429（请求过密）: {url}")
            if attempt == 0:
                time.sleep(_retry_after(r) + random.uniform(0.2, 0.8))
                continue
            raise last
        if 500 <= r.status_code < 600:
            last = r
            if attempt == 0:
                time.sleep(1.0 + random.uniform(0.2, 0.8))
                continue
            r.raise_for_status()
        r.raise_for_status()  # 4xx 直接抛，不浪费一次重试
        return r
    if isinstance(last, Exception):
        raise last
    raise RuntimeError(f"请求失败: {url}")


# ---------- 免 key HTML 引擎 ----------

_bing_local = threading.local()


def _bing_session(timeout=10):
    """每线程一份预热过的 Bing session（进程内复用）：先访问首页拿 cookie。
    2026-10-01 A/B 实测：不预热时部分查询整页跑题（"重庆 高考冲刺班 提分" 10/10 全是华为官网），
    预热 + form=QBRE 后恢复正常，且正常查询的结果与不预热完全一致（无副作用）。"""
    s = getattr(_bing_local, "sess", None)
    if s is None:
        s = requests.Session()
        try:
            # 走 cn.bing.com 直连（www 实测 DNS/重定向要 17s+）；预热是 best-effort，
            # 最多等 4s，失败也继续搜索（搜索本身实测 0.2s）。
            s.get("https://cn.bing.com/", headers=headers(), timeout=(2, 2))
        except Exception:
            pass  # 预热失败也继续（退化为旧行为，不影响可用性）
        _bing_local.sess = s
    return s


def bing_html(query, count=10, timeout=15, config=None):
    # 注意：bing 对引号严格查询常返回零结果+推荐卡片（复用b_algo类，解析即垃圾）——不加引号
    # 预热 + form=QBRE：治"整页离题诱饵页"（2026-10-01 实测，见 TROUBLESHOOTING.md）
    # 单引擎总预算：预热与搜索共用 timeout（2026-11-28 实测预热 10s + 搜索 15s 会把单引擎拖到 30s）
    t0 = time.time()
    sess = _bing_session(timeout)
    remaining = max(3, timeout - (time.time() - t0))
    conn = min(3, remaining)
    read = max(1, remaining - conn)
    url = (f"https://cn.bing.com/search?q={quote_plus(query)}"
           f"&count={min(max(count, 10), 50)}&mkt=zh-CN&setlang=zh-hans&form=QBRE")
    r = sess.get(url, headers=headers(), timeout=(conn, read))
    if r.status_code >= 400:
        raise RuntimeError(f"Bing HTTP {r.status_code}——换引擎或稍后重试")
    if looks_blocked(r.text, r.status_code):
        raise RuntimeError("Bing 反爬拦截页——换引擎或稍后重试")
    soup = BeautifulSoup(r.text, "html.parser")
    items = []
    for li in soup.select("li.b_algo"):
        a = li.select_one("h2 a")
        if not a or not a.get("href"):
            continue
        p = li.select_one("p")
        items.append({"title": a.get_text(strip=True),
                      "url": a["href"].split("&")[0],
                      "snippet": p.get_text(strip=True) if p else ""})
        if len(items) >= count:
            break
    return items


def ddg_html(query, count=10, timeout=15, config=None):
    r = requests.post("https://html.duckduckgo.com/html/", data={"q": query},
                      headers=headers(), timeout=timeout,
                      proxies=proxies_for("ddg_html", config))
    r.raise_for_status()
    if looks_blocked(r.text, r.status_code):
        raise RuntimeError("DuckDuckGo 反爬/异常页——检查代理或换引擎")
    soup = BeautifulSoup(r.text, "html.parser")
    items = []
    for a in soup.select("a.result__a"):
        href = a.get("href", "")
        if href.startswith("//duckduckgo.com/l/"):
            qs = parse_qs(urlparse("https:" + href).query)
            href = qs.get("uddg", [""])[0]
        if not href:
            continue
        sn = a.find_parent("div", class_="result")
        snippet = ""
        if sn:
            p = sn.select_one("a.result__snippet")
            if p:
                snippet = p.get_text(strip=True)
        items.append({"title": a.get_text(strip=True), "url": href, "snippet": snippet})
        if len(items) >= count:
            break
    return items


def _baidu_captcha(url, text):
    """识别百度安全验证页：按 IP 限流时百度会 302 到 seccaptcha/bioc-static 的验证页，
    HTTP 仍是 200、正文只有一段 JS——不识别的话会误报“零结果”，用户不知道是被限流。"""
    u = str(url or "")
    t = (text or "")[:4000]
    return ("seccaptcha" in u or "bioc-static.cdn.bcebos.com" in u
            or "wappass.baidu.com" in u or "百度安全验证" in t)


def baidu_html(query, count=10, timeout=15, config=None):
    """百度结果页（2026-09 Scrapling 版）：
    - 主路径 Fetcher（curl_cffi TLS 指纹）绕 requests 被降级/验证页
    - mu 属性直出真实 URL，免跳转 HEAD 还原
    - 摘要 class-free：容器纯文本剥 script/style/标签/标题（治 class 随改版失效——
      2026-08 content-right_8Zs40 → 2026-09 cos-* 设计系统两次实锤）
    - 解析失败降级 requests+bs4 手写路径
    - 安全验证页（IP 限流）抛 RuntimeError，不伪装成“零结果”"""
    # rn 保底 10：小 rn 页面被百度自家聚合卡（无 h3 的 wenda/百科卡）占满，organic 占比过低
    url = f"https://www.baidu.com/s?wd={quote_plus(query)}&rn={min(max(count, 10), 20)}&ie=utf-8"
    items = []
    try:
        from scrapling.fetchers import Fetcher
        # scrapling 在导入时会把 logger 重设成 INFO，所以要在导入之后再压一次
        logging.getLogger("scrapling").setLevel(logging.WARNING)
        resp = Fetcher.get(url, stealthy_headers=True, impersonate="chrome", timeout=timeout)
        if resp.status == 200:
            if _baidu_captcha(getattr(resp, "url", ""), getattr(resp, "html_content", "")):
                raise RuntimeError("百度安全验证（IP 限流）——换 baidu_html 以外的引擎，或等 30-60 分钟再试")
            for it in resp.css("div.c-container"):
                mu = (it.attrib.get("mu") or "").strip()
                if "nourl" in mu or "recommend_list" in mu:
                    continue
                h = it.css("h3 a")
                if not h:
                    continue
                title = " ".join(h[0].get_all_text(strip=True).split())
                if not title:
                    continue
                href = mu or (h[0].attrib.get("href") or "")
                if not href:
                    continue
                html = it.html_content or ""
                html = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
                text = " ".join(re.sub(r"<[^>]+>", " ", html).split())
                import html as _html
                text = _html.unescape(text)  # 剥标签后残留的 &lt; 等实体
                if text.startswith(title):
                    text = text[len(title):].strip()
                items.append({"title": title, "url": href, "snippet": text[:300]})
                if len(items) >= count:
                    break
    except RuntimeError:
        raise  # 安全验证页：明确上报，不再走兜底重复撞墙
    except ImportError:
        pass  # scrapling 未装 → 直接走兜底
    except Exception:
        items = []  # scrapling 路径其他失败 → 清空走兜底
    if not items:
        items = _baidu_html_fallback(query, count, timeout)
    # 兜底/链接还原：baidu.com/link?url= 跳转链 HEAD 跟随（mu 直出后仅兜底路径会命中）
    from concurrent.futures import ThreadPoolExecutor
    def _resolve(u):
        if "baidu.com/link?url=" not in u:
            return u
        try:
            r = requests.head(u, allow_redirects=True, timeout=3, headers=headers())
            return r.url or u
        except Exception:
            return u
    with ThreadPoolExecutor(max_workers=5) as ex:
        resolved = list(ex.map(_resolve, [it["url"] for it in items]))
    for it, u in zip(items, resolved):
        it["url"] = u
    return items


def _baidu_html_fallback(query, count=10, timeout=15):
    """requests+bs4 手写路径（scrapling 失效/未装时兜底）。"""
    url = f"https://www.baidu.com/s?wd={quote_plus(query)}&rn={min(count, 20)}&ie=utf-8"
    hdr = headers()
    hdr["Referer"] = "https://www.baidu.com/"
    r = _get(url, hdr, timeout)
    if _baidu_captcha(r.url, r.text):
        raise RuntimeError("百度安全验证（IP 限流）——换 baidu_html 以外的引擎，或等 30-60 分钟再试")
    soup = BeautifulSoup(r.text, "html.parser")
    items = []
    for h3 in soup.select("div.result h3, h3.t"):
        a = h3.find("a", href=True)
        if not a:
            continue
        title = a.get_text(strip=True)
        if not title:
            continue
        container = h3.find_parent("div", class_=re.compile(r"result|c-container"))
        snippet = ""
        if container:
            p = container.select_one("span[class*=content-right], div[class*=c-span-last]")
            if p:
                snippet = p.get_text(strip=True)[:300]
        items.append({"title": title, "url": a["href"], "snippet": snippet})
        if len(items) >= count:
            break
    return items


# ---------- API 引擎 ----------

def tavily(query, count=10, timeout=20, key=None, config=None, days=None):
    """Tavily API：质量最高，支持 include_domains / topic / search_depth / time_range。"""
    key = key or api_key("tavily")
    if not key:
        raise KeyError("TAVILY_API_KEY 未配置")
    tcfg = (config or {}).get("tavily") or {}
    body = {"query": query, "max_results": min(count, 20),
            "search_depth": tcfg.get("search_depth", "basic"),
            "include_answer": False, "include_raw_content": False}
    tr = _recency_bucket(days, {"day": 1, "week": 7, "month": 31, "year": 365})
    if tr:
        body["time_range"] = tr  # tavily 原生时间过滤：day/week/month/year
    base = (tcfg.get("api_base") or "https://api.tavily.com").rstrip("/")
    r = requests.post(f"{base}/search", json=body,
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                      timeout=timeout)
    r.raise_for_status()
    data = r.json()
    out = []
    for it in data.get("results") or []:
        out.append({"title": it.get("title", ""), "url": it.get("url", ""),
                    "snippet": it.get("content", "")[:400]})
    return out


def bailian(query, count=10, timeout=25, key=None, config=None, days=None):
    """阿里百炼 WebSearch MCP（stateless HTTP）：国内通道，中文质量高。
    接口无时间过滤参数——--days 对本引擎是 no-op（上层如实标注）。"""
    key = key or dashscope_key(config)
    if not key:
        raise KeyError("DASHSCOPE_API_KEY 未配置")
    base = ((config or {}).get("dashscope") or {}).get("mcp_base") or "https://dashscope.aliyuncs.com/api/v1/mcps"
    url = f"{base}/WebSearch/mcp"
    hdr = {"Authorization": key, "Content-Type": "application/json"}

    def _post(payload):
        r = requests.post(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                          headers=hdr, timeout=timeout)
        r.raise_for_status()
        return r.json()

    _post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
           "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                      "clientInfo": {"name": "advanced-web-search", "version": "2.0"}}})
    resp = _post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                  "params": {"name": "bailian_web_search",
                             "arguments": {"query": query, "count": min(count, 10)}}})
    if resp.get("error"):
        raise RuntimeError(f"MCP error: {str(resp['error'])[:120]}")
    pages = json.loads(resp["result"]["content"][0]["text"]).get("pages", [])
    return [{"title": p.get("title", ""), "url": p.get("url", ""),
             "snippet": p.get("snippet", "")} for p in pages]


def enhanced_search(query, count=10, timeout=30, config=None, key=None, days=None):
    """百炼 EnhancedSearch MCP（search_pro）：IQS 增强版搜索引擎，权威站点优先召回。
    接口仅 query 参数（additionalProperties=false，无 count），固定返回 10 条
    （官方宣称召回 40-80 后精选）。字段与 bailian 基础版同构。2026-09-13 实测接入。
    接口无时间过滤参数——--days 对本引擎是 no-op（上层如实标注）。"""
    key = key or dashscope_key(config)
    if not key:
        raise KeyError("DASHSCOPE_API_KEY 未配置")
    base = ((config or {}).get("dashscope") or {}).get("mcp_base") or "https://dashscope.aliyuncs.com/api/v1/mcps"
    url = f"{base}/EnhancedSearch/mcp"
    hdr = {"Authorization": key, "Content-Type": "application/json"}

    def _post(payload):
        r = requests.post(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                          headers=hdr, timeout=timeout)
        r.raise_for_status()
        return r.json()

    _post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
           "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                      "clientInfo": {"name": "advanced-web-search", "version": "2.1"}}})
    resp = _post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                  "params": {"name": "search_pro",
                             "arguments": {"query": query[:500]}}})  # query 上限 500 字
    if resp.get("error"):
        raise RuntimeError(f"MCP error: {str(resp['error'])[:120]}")
    pages = json.loads(resp["result"]["content"][0]["text"]).get("pages", [])
    return [{"title": p.get("title", ""), "url": p.get("url", ""),
             "snippet": p.get("snippet", "")} for p in pages]



def _recency_bucket(days, buckets):
    """--days N → 引擎原生时间档。buckets: {档名: 天数上限}，取第一个 N<=上限 的档；超档/无 N 返回 None。"""
    if not days:
        return None
    for name, cap in buckets.items():
        if days <= cap:
            return name
    return None


def _zhipu_call(query, count, timeout, key, search_engine, recency=None,
                domain=None, content_size=None, config=None):
    """智谱 Web Search API 通用调用。
    实测坑（2026-09-23）：
    - `search_intent` 是必需字段且 **true 会导致 0 条**（意图识别拦截建议类查询）→ 恒传 false
    - count 不按传入值精确返回（实测请求 10 返回 15/50；sogou 档文档称枚举 10-50 且
      同时指定 domain+recency 时不生效）→ 客户端截断兜底
    - 部分查询 link 全空/畸形（已过滤）
    - search_recency_filter: oneDay/oneWeek/oneMonth/oneYear/noLimit（全档支持）
    - search_domain_filter: 白名单域名（std/pro/sogou 支持；实测量化正常）
    - content_size: medium（摘要）/ high（长正文）（全档支持）"""
    body = {"search_engine": search_engine, "search_query": query[:70],
            "search_intent": False, "count": min(max(count, 1), 50)}
    if recency:
        body["search_recency_filter"] = recency
    if domain:
        body["search_domain_filter"] = domain
    if content_size:
        body["content_size"] = content_size
    base = ((config or {}).get("zhipu") or {}).get("api_base") or "https://open.bigmodel.cn/api/paas/v4/web_search"
    r = requests.post(base, json=body,
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                      timeout=timeout)
    r.raise_for_status()
    items = []
    for it in r.json().get("search_result") or []:
        link = it.get("link") or ""
        # 实测坑：①个别条目 url 空 ②url 有邮箱等畸形值（xurx@eol.cn）→ 只收 http(s)
        # 2026-09-29 新发现：**开启 search_recency_filter 后服务端系统性返回 link=""**
        # （裸测 oneWeek/oneMonth 各 10 条原始结果全部无链，noLimit 正常）——此时收
        # 无链条目并标 url_missing=True，让 --days 仍能拿到"最近有什么"的标题+日期，
        # URL 缺失由上层如实呈现（用标题回搜即可溯源）。
        if link.startswith(("http://", "https://")):
            items.append({"title": it.get("title", ""), "url": link,
                          "snippet": it.get("content", ""), "media": it.get("media", ""),
                          "publish_date": it.get("publish_date", "")})
        elif recency:
            items.append({"title": it.get("title", ""), "url": "",
                          "url_missing": True, "snippet": it.get("content", ""),
                          "media": it.get("media", ""), "publish_date": it.get("publish_date", "")})
        else:
            continue
        if len(items) >= count:  # 实测坑：count 参数无效，服务端超发（请求10返回50）→ 客户端截断
            break
    return items


def zhipu(query, count=10, timeout=25, config=None, key=None, days=None):
    """智谱 Web Search（search_std，0.01元/次——日常查询平价主力，count 1-50）。
    days：--days N 原生时间过滤（oneDay/oneWeek/oneMonth/oneYear/noLimit 自动取档）。"""
    key = key or api_key("zhipu", config)
    if not key:
        raise KeyError("ZHIPU_API_KEY / secrets.json['zhipu'] 未配置")
    zcfg = (config or {}).get("zhipu") or {}
    engine_name = zcfg.get("search_engine", "search_std")
    recency = _recency_bucket(days, {"oneDay": 1, "oneWeek": 7, "oneMonth": 31, "oneYear": 365})
    return _zhipu_call(query, count, timeout, key, engine_name, recency=recency, config=config)


def zhipu_sogou(query, count=10, timeout=25, config=None, key=None, days=None):
    """智谱 search_pro_sogou（0.05元/次）：覆盖知乎+腾讯生态（企鹅号/新闻）——内容面补位。"""
    key = key or api_key("zhipu", config)
    if not key:
        raise KeyError("ZHIPU_API_KEY / secrets.json['zhipu'] 未配置")
    recency = _recency_bucket(days, {"oneDay": 1, "oneWeek": 7, "oneMonth": 31, "oneYear": 365})
    return _zhipu_call(query, count, timeout, key, "search_pro_sogou", recency=recency, config=config)


def wiki(query, count=5, timeout=90, config=None):
    """Wikimedia 百科（智谱 MCP broker `wiki` 服务，tool=wikipediaSearch，0.01元/次）。

    返回百科词条（标题 + 正文摘要 + 词条 URL），**不是通用网页检索**：
    200+ 语言，适合"某概念/事件/人物是什么"的定名与背景；不适合时效性/政策类查询
    （需要最新网页时用 zhipu/search_std 或 --fuse）。
    截至 2026-09-27 实测：中英文查询均可（英文词条返回中文条目），articleBody 完整；
    **服务在智谱侧，无需梯子**（源站被墙不影响本通道）。
    ⚠️ 两点如实记录：①命中偏窄且排序偶有不准（查"高考"首位返回"俄罗斯高考"、
      "Newton"返回"曼联"）——适合已知词条名的定名/背景核实，不适合开放式检索；
    ②少数条目无 detailedDescription，此时 url 落 result.url（词条官方站，非维基页）。
    结构：{"status":200,"msg":[{"resultScore":N,"result":{name, description,
          url, detailedDescription:{articleBody, url}}}]}
    """
    from common import mcp_broker_call, mcp_json
    parts = mcp_broker_call("wiki", "wikipediaSearch", {"src": query},
                            timeout=timeout, config=config)
    data = mcp_json(parts[0]) if parts else None
    items = []
    for it in (data or {}).get("msg") or []:
        r = it.get("result") or {}
        dd = r.get("detailedDescription") or {}
        body = dd.get("articleBody") or r.get("description") or ""
        url = dd.get("url") or r.get("url") or ""
        if not (r.get("name") or body or url):
            continue
        entry = {"title": r.get("name", ""), "url": url, "snippet": body[:400],
                 "wiki_type": r.get("description", ""),
                 "score": it.get("resultScore")}
        if r.get("url") and r["url"] != url:
            entry["official_url"] = r["url"]  # 词条官方站（维基 url 之外的第二字段）
        items.append(entry)
        if len(items) >= count:
            break
    return items


def firecrawl(query, count=10, timeout=20, config=None):
    """Firecrawl Search（免 key 可用，低速率；有 key 则更高额度）。

    2026-11-28 实测：无 key 直接 POST 返回 200，中文查询（"无尽的拉格朗日 永恒风暴 舰船"）
    首条即 bwiki 词条；响应含 data.web[]（url/title/description）与 creditsUsed。
    免费额度：1,000 credits/月（约 500 次搜索），key 放 secrets.json['firecrawl'] 或 FIRECRAWL_API_KEY。
    文档：https://docs.firecrawl.dev/features/search
    """
    cfg = (config or {}).get("firecrawl") or {}
    url = cfg.get("api_base") or "https://api.firecrawl.dev/v2/search"
    hdr = headers()
    hdr["Content-Type"] = "application/json"
    key = api_key("firecrawl", config)
    if key:
        hdr["Authorization"] = f"Bearer {key}"
    body = {"query": query, "limit": min(max(count, 1), 20), "sources": ["web"]}
    r = requests.post(url, json=body, headers=hdr, timeout=timeout,
                      proxies=proxies_for("firecrawl", config))
    if r.status_code in (401, 402, 403, 429):
        raise RuntimeError(f"Firecrawl HTTP {r.status_code}: {r.text[:160]}")
    r.raise_for_status()
    data = r.json()
    items = []
    for it in ((data.get("data") or {}).get("web") or []):
        if not it.get("url"):
            continue
        items.append({"title": it.get("title") or "", "url": it["url"],
                      "snippet": (it.get("description") or "")[:300]})
        if len(items) >= count:
            break
    return items


def exa(query, count=10, timeout=20, config=None, days=None):
    """Exa Search（需 key；免费 $10/月，约 2,500 次 Lite 搜索）。

    默认 type=lite（低成本、低延迟，从 Exa 索引直接返回，不实时抓页）；
    config.exa.search_type 可改 auto/fast/deep 等，费用随之变化。
    key 放 secrets.json['exa'] 或 EXA_API_KEY；文档：https://exa.ai/docs/reference/search
    """
    cfg = (config or {}).get("exa") or {}
    url = cfg.get("api_base") or "https://api.exa.ai/search"
    key = api_key("exa", config)
    if not key:
        raise KeyError("EXA_API_KEY / secrets.json['exa'] 未配置")
    body = {"query": query, "numResults": min(max(count, 1), 20),
            "type": cfg.get("search_type") or "lite",
            "contents": {"text": {"maxCharacters": 300}}}
    if days:
        from datetime import date, timedelta
        body["startPublishedDate"] = (date.today() - timedelta(days=days)).isoformat()
    hdr = headers()
    hdr["Content-Type"] = "application/json"
    hdr["x-api-key"] = key
    r = requests.post(url, json=body, headers=hdr, timeout=timeout,
                      proxies=proxies_for("exa", config))
    if r.status_code in (401, 402, 403, 429):
        raise RuntimeError(f"Exa HTTP {r.status_code}: {r.text[:160]}")
    r.raise_for_status()
    data = r.json()
    items = []
    for it in data.get("results") or []:
        if not it.get("url"):
            continue
        snippet = (it.get("summary") or it.get("text")
                   or ((it.get("highlights") or [""])[0]) or "")
        items.append({"title": it.get("title") or "", "url": it["url"],
                      "snippet": snippet[:300],
                      "publish_date": it.get("publishedDate") or ""})
        if len(items) >= count:
            break
    return items


def tinyfish(query, count=10, timeout=20, config=None, days=None):
    """TinyFish TinySearch（需 key；免费 12,000 次/天，30 次/分、500 次/小时）。

    2026-11-28 实测：无 key 返回 401 MISSING_API_KEY；endpoint 可经代理访问。
    key 放 secrets.json['tinyfish'] 或 TINYFISH_API_KEY。
    文档：https://docs.tinyfish.ai/search-api/reference
    """
    cfg = (config or {}).get("tinyfish") or {}
    url = cfg.get("api_base") or "https://api.search.tinyfish.ai"
    key = api_key("tinyfish", config)
    if not key:
        raise KeyError("TINYFISH_API_KEY / secrets.json['tinyfish'] 未配置")
    params = {"query": query, "page": 0}
    if cfg.get("location"):
        params["location"] = cfg["location"]
    if cfg.get("language"):
        params["language"] = cfg["language"]
    if days:
        from datetime import date, timedelta
        params["after_date"] = (date.today() - timedelta(days=days)).isoformat()
    hdr = headers()
    hdr["X-API-Key"] = key
    r = _get(url, hdr, timeout, params=params, proxies=proxies_for("tinyfish", config))
    data = r.json()
    items = []
    for it in data.get("results") or []:
        if not it.get("url"):
            continue
        items.append({"title": it.get("title") or "", "url": it["url"],
                      "snippet": (it.get("snippet") or "")[:300],
                      "publish_date": it.get("date") or ""})
        if len(items) >= count:
            break
    return items


ENGINES = {"bing_html": bing_html, "ddg_html": ddg_html, "baidu_html": baidu_html,
           "firecrawl": firecrawl, "exa": exa, "tinyfish": tinyfish,
           "tavily": tavily, "bailian": bailian,
           "enhanced_search": enhanced_search,
           "zhipu": zhipu, "zhipu_sogou": zhipu_sogou, "wiki": wiki}

# 原生支持时间过滤（--days）的引擎；名单外的引擎收到 days 也不支持，search.py 如实标注
TIME_CAPABLE = {"zhipu", "zhipu_sogou", "tavily", "exa", "tinyfish"}

# 引擎可达性备注（写入结果便于排障）
NOTES = {
    "bing_html": "国内可达；预热 cookie+QBRE 治整页离题（2026-10-01 实测）",
    "ddg_html": "默认网络被墙，需梯子（vpn_engines 分流自动走代理）",
    "firecrawl": "免 key 可用（低速率）；免费 1000 credits/月（约 500 次搜索），有 key 更高额度。2026-11-28 中文实测正常",
    "exa": "需 EXA_API_KEY；免费 $10/月（约 2500 次 Lite 搜索）；默认 type=lite，config.exa.search_type 可换",
    "tinyfish": "需 TINYFISH_API_KEY；TinySearch 免费 12000 次/天（30 次/分、500 次/小时）；本机需代理时把 tinyfish 加进 vpn_engines",
    "tavily": "免费 1000 次/月，需 TAVILY_API_KEY；索引为 AI 检索调优，官方页命中率最高",
    "bailian": "需 DASHSCOPE_API_KEY；国内直连，中文质量高",
    "enhanced_search": "需 DASHSCOPE_API_KEY；IQS 增强版，权威站点优先；固定 10 条无 count 参数；按次计费（额度以百炼控制台为准）",
    "zhipu": "需智谱 key（secrets.json zhipu）；search_std 0.01元/次，count 1-50，返回 publish_date/media，支持域名+时间过滤。⚠️ 2026-09-29 裸测：**开 search_recency_filter 后服务端 link 字段全空**（10/10），引擎此时返回 url_missing=True 的无链条目（标题+日期可用）",
    "zhipu_sogou": "需智谱 key；search_pro_sogou 0.05元/次，覆盖知乎+腾讯生态。recency 模式同 zhipu（link 全空→url_missing）",
    "wiki": "需智谱 key；Wikimedia 百科词条（0.01元/次，单源非全网检索），按需 --engine wiki，不进默认池",
}
