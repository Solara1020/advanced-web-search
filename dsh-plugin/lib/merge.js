/**
 * Merge, dedupe, and rank engine-local hits.
 *
 * Ranking is agreement-first: a destination several engines independently
 * returned outranks one only a single engine returned, which is what keeps a
 * single engine's SEO-picked ordering from deciding the answer alone.
 *
 * @module dsh-advanced-web-search/merge
 */

/**
 * Query parameters that only identify the click, never the document.
 *
 * The list is deliberately namespaced-looking rather than "every short word
 * that appears in tracking URLs": a bare `from`, `ref`, or `source` is as likely
 * to select content as to mark a click, and merging on it would answer with the
 * wrong document. Listing one page twice is visible; collapsing two pages into
 * one is not.
 */
const TRACKING_PARAMS = [
  /^utm_/i, /^gclid$/i, /^fbclid$/i, /^msclkid$/i, /^yclid$/i, /^spm$/i, /^scm$/i,
  /^rsv_/i, /^_trksid$/i, /^_trkparms$/i, /^ved$/i, /^ei$/i, /^oq$/i, /^aqs$/i, /^sclient$/i,
]

/** Hosts that only ever appear when a click-tracking link could not be unwrapped. */
const TRACKING_HOSTS = new Set(['go.microsoft.com', 'r.bing.com', 'www.bing.com', 'cn.bing.com'])

/**
 * Canonicalize a hit's URL so the same document from two engines collapses to
 * one key.
 *
 * Only what identifies the document is rewritten: tracking parameters are
 * dropped, the host is lowercased, and a redundant trailing slash is removed.
 * Everything else — port and fragment included — is preserved, because
 * `#/article/1` and `#/article/2` are different destinations and a non-default
 * port is a different origin. Collapsing those would silently answer with the
 * wrong document, which is worse than listing the same page twice.
 * @param raw - URL as returned by an engine.
 * @returns the canonical URL, or `undefined` when it is not a usable destination.
 */
export function normalizeUrl (raw) {
  let parsed
  try {
    parsed = new URL(raw)
  } catch {
    return undefined
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return undefined
  if (parsed.hostname === '') return undefined
  if (TRACKING_HOSTS.has(parsed.hostname.toLowerCase())) return undefined
  const host = parsed.host.toLowerCase().replace(/^www\./, '')
  if (host === '') return undefined
  if (host === 'duckduckgo.com' || host === 'baidu.com' || host === 'bing.com') {
    const isTrackingPath = /^\/(l|link|ck|search)/i.test(parsed.pathname)
    if (isTrackingPath) return undefined
  }
  const params = [...parsed.searchParams.entries()]
    .filter(([key]) => !TRACKING_PARAMS.some(pattern => pattern.test(key)))
    .sort(([a], [b]) => a.localeCompare(b))
  const search = params.length === 0 ? '' : `?${new URLSearchParams(params).toString()}`
  const path = parsed.pathname.replace(/\/+$/, '')
  return `${parsed.protocol}//${host}${path}${search}${parsed.hash}`
}

/**
 * Host part of a normalized URL.
 * @param url - a normalized URL.
 * @returns its hostname.
 */
export function hostOf (url) {
  return new URL(url).hostname
}

/**
 * Whether a host is excluded by an operator-supplied domain list. A list entry
 * matches the host itself and any subdomain of it.
 * @param host - candidate host.
 * @param domains - configured domains.
 * @returns true when the host is excluded.
 */
export function matchesDomain (host, domains) {
  return domains.some(domain => {
    const normalized = domain.trim().toLowerCase().replace(/^www\./, '')
    return normalized !== '' && (host === normalized || host.endsWith(`.${normalized}`))
  })
}

/**
 * @typedef {object} MergeOptions
 * @property {string[]} preferredDomains - hosts promoted ahead of equal-agreement hits.
 * @property {string[]} blockedDomains - hosts dropped outright.
 * @property {number} limit - maximum sources to return.
 */

/**
 * Collapse per-engine hit lists into one ranked, deduped source list.
 * Hits agreeing across engines merge; the surviving title and the longest
 * snippet win, because a longer excerpt is the more useful one to show.
 * @param perEngine - each engine's hits, in engine priority order.
 * @param options - domain policy and result bound.
 * @returns deduped sources in rank order, capped to `limit`.
 */
export function mergeHits (perEngine, options) {
  const merged = new Map()
  perEngine.forEach((hits, engineIndex) => {
    hits.forEach(hit => {
      const url = normalizeUrl(hit.url)
      if (url === undefined) return
      const host = hostOf(url)
      if (options.blockedDomains.length > 0 && matchesDomain(host, options.blockedDomains)) return
      const existing = merged.get(url)
      if (existing === undefined) {
        merged.set(url, {
          url,
          title: hit.title,
          snippet: hit.snippet,
          engines: new Set([hit.engine]),
          bestEngineIndex: engineIndex,
          bestRank: hit.rank,
        })
        return
      }
      existing.engines.add(hit.engine)
      if (hit.snippet.length > existing.snippet.length) existing.snippet = hit.snippet
      if (existing.title === '' && hit.title !== '') existing.title = hit.title
      if (engineIndex < existing.bestEngineIndex || (engineIndex === existing.bestEngineIndex && hit.rank < existing.bestRank)) {
        existing.bestEngineIndex = engineIndex
        existing.bestRank = hit.rank
      }
    })
  })

  const ranked = [...merged.values()].map(entry => {
    const host = hostOf(entry.url)
    return {
      ...entry,
      preferred: options.preferredDomains.length > 0 && matchesDomain(host, options.preferredDomains),
    }
  })
  ranked.sort((a, b) => {
    if (a.preferred !== b.preferred) return a.preferred ? -1 : 1
    if (a.engines.size !== b.engines.size) return b.engines.size - a.engines.size
    if (a.bestEngineIndex !== b.bestEngineIndex) return a.bestEngineIndex - b.bestEngineIndex
    return a.bestRank - b.bestRank
  })

  return ranked.slice(0, options.limit).map(entry => {
    const source = { url: entry.url, title: entry.title }
    if (entry.snippet !== '') source.snippet = entry.snippet
    return source
  })
}
