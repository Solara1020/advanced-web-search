/**
 * Keyless HTML search engines.
 *
 * Each engine returns raw, engine-local hits: nothing here merges, dedupes,
 * ranks, or filters. A hit this module cannot attribute to a real destination
 * URL is dropped rather than guessed at.
 *
 * @module dsh-advanced-web-search/engines
 */

import { attr, blocksBy, cjkLength, decodeEntities, textOf } from './html.js'

/** Browser identity sent to every engine; the keyless channels answer plain clients with filler. */
const USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36'

/** Hits requested from one engine before merging; the seam applies the caller's own cap afterwards. */
export const PER_ENGINE_LIMIT = 20

/** How long a failed warm-up is trusted before the engine tries again. */
const WARMUP_RETRY_MS = 60_000

/**
 * @typedef {object} RawHit
 * @property {string} url - absolute destination URL.
 * @property {string} title - result title, possibly empty.
 * @property {string} snippet - short excerpt, possibly empty.
 * @property {string} engine - engine id that produced the hit.
 * @property {number} rank - 1-based position within that engine's list.
 */

/**
 * @typedef {object} EngineContext
 * @property {number} timeoutMs - per-request timeout.
 * @property {string} language - `Accept-Language` header value.
 * @property {AbortSignal} [signal] - the caller's cancellation signal.
 * @property {{ cookies: Record<string, { cookie: string, at: number }> }} state - per-provider warm-up state.
 */

/**
 * The signal bounding one engine's whole work — warm-up plus search.
 *
 * The provider supplies one timeout-bounded signal per engine so a single
 * budget covers both requests; called directly, an engine falls back to its own
 * per-request timeout.
 * @param context - engine context.
 * @returns the signals to combine for one request.
 */
function requestSignals (context) {
  return context.signal === undefined
    ? [AbortSignal.timeout(context.timeoutMs)]
    : [context.signal]
}

/**
 * Fetch one URL as text, bounded by the engine timeout and the caller's signal.
 * @param url - absolute URL.
 * @param context - engine context.
 * @param cookie - `Cookie` header value; omitted when empty.
 * @returns the response body.
 * @throws {Error} when the response is not ok or the request fails or times out.
 */
async function getText (url, context, cookie = '') {
  const headers = {
    'user-agent': USER_AGENT,
    accept: 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'accept-language': context.language,
  }
  if (cookie !== '') headers.cookie = cookie
  const response = await fetch(url, { headers, redirect: 'follow', signal: AbortSignal.any(requestSignals(context)) })
  if (!response.ok) throw new Error(`HTTP ${response.status}`)
  return await response.text()
}

/**
 * Obtain an engine's first-visit cookies, once per provider lifetime.
 *
 * Both HTML channels answer a client that has never visited their origin with a
 * verification or filler page rather than a result list, and both set the
 * cookies that change that on their homepage. A failed warm-up is retried after
 * {@link WARMUP_RETRY_MS} so one transient failure does not disable an engine
 * for the whole session.
 * @param engineId - engine id, used as the cache key.
 * @param origin - the engine's homepage.
 * @param context - engine context.
 * @returns the `Cookie` header value, empty when the warm-up failed.
 */
async function warmUpCookies (engineId, origin, context) {
  const cached = context.state.cookies[engineId]
  if (cached !== undefined && (cached.cookie !== '' || Date.now() - cached.at < WARMUP_RETRY_MS)) {
    return cached.cookie
  }
  let cookie = ''
  let cancelled = false
  try {
    const response = await fetch(origin, {
      headers: { 'user-agent': USER_AGENT, 'accept-language': context.language },
      redirect: 'follow',
      signal: AbortSignal.any(requestSignals(context)),
    })
    cookie = response.headers.getSetCookie().map(value => value.split(';')[0]).filter(Boolean).join('; ')
    await response.body?.cancel()
  } catch {
    // A failed warm-up is not fatal: the search still runs, and this engine
    // simply contributes nothing when its channel needs the cookies.
    cancelled = context.signal?.aborted === true
  }
  // A cancellation is the caller's decision, not this engine's verdict, so it
  // must not suppress the next attempt for the whole retry window.
  if (!cancelled) context.state.cookies[engineId] = { cookie, at: Date.now() }
  return cookie
}

/**
 * Extract the destination URL from an engine's click-tracking link.
 * @param href - link as found in the markup.
 * @returns the decoded absolute URL, or `undefined` when the link carries no destination.
 */
function unwrapTrackingLink (href) {
  if (href === undefined || href === '') return undefined
  if (href.startsWith('//')) href = `https:${href}`
  let parsed
  try {
    parsed = new URL(href, 'https://duckduckgo.com')
  } catch {
    return undefined
  }
  if (parsed.hostname.endsWith('duckduckgo.com') && parsed.pathname.startsWith('/l/')) {
    const target = parsed.searchParams.get('uddg')
    if (target !== null) return target
  }
  // Bing wraps some results as /ck/a?…&u=a1<base64url of the destination>.
  if (parsed.hostname === 'www.bing.com' && parsed.pathname.startsWith('/ck/')) {
    const encoded = parsed.searchParams.get('u')
    if (encoded !== null && encoded.startsWith('a1')) {
      try {
        const decoded = Buffer.from(encoded.slice(2).replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8')
        if (/^https?:\/\//i.test(decoded)) return decoded
      } catch {
        return undefined
      }
    }
    return undefined
  }
  return parsed.href
}

/** Collect the first `href` in a fragment that points at a destination (not at the engine itself). */
function firstExternalHref (html, engineHost) {
  for (const match of html.matchAll(/<a\b[^>]*>/gi)) {
    const href = attr(match[0], 'href')
    if (href === undefined || !/^https?:|^\/\//i.test(href)) continue
    const resolved = unwrapTrackingLink(href)
    if (resolved === undefined) continue
    try {
      const host = new URL(resolved).hostname
      if (host === engineHost || host.endsWith(`.${engineHost}`)) continue
    } catch {
      continue
    }
    return resolved
  }
  return undefined
}

/**
 * Bing's HTML channel. Bing answers a cold client with off-topic filler rather
 * than an empty page, so the homepage cookies are fetched before the first search.
 * @param query - search terms.
 * @param context - engine context.
 * @returns engine-local hits.
 */
async function bing (query, context) {
  const cookie = await warmUpCookies('bing', 'https://www.bing.com/', context)
  const url = `https://www.bing.com/search?q=${encodeURIComponent(query)}&form=QBRE&count=${PER_ENGINE_LIMIT}`
  return parseBing(await getText(url, context, cookie))
}

/**
 * Parse Bing's `b_algo` result list.
 *
 * A result is read only from its own heading's anchor. When that anchor cannot
 * be resolved to a destination, the result is dropped rather than paired with
 * some other link in the same block — a wrong URL under a right title is worse
 * than a missing result.
 * @param html - the search page.
 * @returns engine-local hits.
 */
export function parseBing (html) {
  const hits = []
  for (const block of blocksBy(html, '<li class="b_algo"', PER_ENGINE_LIMIT)) {
    const heading = /<h2\b[^>]*>([\s\S]*?)<\/h2>/i.exec(block)
    if (heading === null) continue
    const anchor = /<a\b[^>]*>/i.exec(heading[1])
    if (anchor === null) continue
    const url = unwrapTrackingLink(attr(anchor[0], 'href'))
    if (url === undefined) continue
    const title = textOf(heading[1])
    const paragraph = /<p\b[^>]*>([\s\S]*?)<\/p>/i.exec(block)
    hits.push({
      url,
      title: title === '' ? url : title,
      snippet: paragraph !== null ? textOf(paragraph[1]) : '',
      engine: 'bing',
      rank: hits.length + 1,
    })
    if (hits.length >= PER_ENGINE_LIMIT) break
  }
  return hits
}

/**
 * DuckDuckGo's no-JavaScript HTML channel.
 * @param query - search terms.
 * @param context - engine context.
 * @returns engine-local hits.
 */
async function duckduckgo (query, context) {
  const html = await getText(`https://html.duckduckgo.com/html/?q=${encodeURIComponent(query)}`, context)
  const hits = []
  const anchors = [...html.matchAll(/<a\b[^>]*class="[^"]*result__a[^"]*"[^>]*>([\s\S]*?)<\/a>/gi)]
  anchors.forEach((match, index) => {
    if (hits.length >= PER_ENGINE_LIMIT) return
    const url = unwrapTrackingLink(attr(match[0], 'href'))
    if (url === undefined) return
    // The snippet is read from the window between this result's own anchor and
    // the next one, so a result without a snippet cannot shift every later one.
    const window = html.slice(match.index, anchors[index + 1]?.index ?? html.length)
    const snippet = /<a\b[^>]*class="[^"]*result__snippet[^"]*"[^>]*>([\s\S]*?)<\/a>/i.exec(window)
    const title = textOf(match[1])
    hits.push({
      url,
      title: title === '' ? url : title,
      snippet: snippet === null ? '' : textOf(snippet[1]),
      engine: 'ddg',
      rank: hits.length + 1,
    })
  })
  return hits
}

/**
 * Baidu's HTML channel. Baidu serves an anonymous cold client its security
 * verification page instead of results, so the homepage cookies are fetched first.
 * @param query - search terms.
 * @param context - engine context.
 * @returns engine-local hits.
 */
async function baidu (query, context) {
  const cookie = await warmUpCookies('baidu', 'https://www.baidu.com/', context)
  const html = await getText(`https://www.baidu.com/s?wd=${encodeURIComponent(query)}&rn=${PER_ENGINE_LIMIT}`, context, cookie)
  const hits = []
  for (const block of blocksBy(html, 'class="result c-container', PER_ENGINE_LIMIT)) {
    const declared = /\bmu="([^"]+)"/.exec(block)
    const url = declared !== null ? decodeEntities(declared[1]) : undefined
    const heading = /<h3\b[^>]*>([\s\S]*?)<\/h3>/i.exec(block)
    if (url === undefined && heading === null) continue
    const destination = url ?? firstExternalHref(heading[1], 'baidu.com')
    if (destination === undefined) continue
    const title = heading !== null ? textOf(heading[1]) : ''
    const body = textOf(block.slice(heading !== null ? heading.index + heading[0].length : 0))
    hits.push({
      url: destination,
      title: title === '' ? destination : title,
      snippet: bestSnippet(body),
      engine: 'baidu',
      rank: hits.length + 1,
    })
    if (hits.length >= PER_ENGINE_LIMIT) break
  }
  return hits
}

/**
 * Pick the most content-bearing excerpt from a container's flattened text.
 * @param body - container text with the title removed.
 * @returns at most 300 characters of the densest segment.
 */
function bestSnippet (body) {
  if (body.length <= 300) return body
  const segments = body.split(/(?<=[。！？!?；;])|\s{2,}/).filter(segment => segment.trim().length > 0)
  let best = ''
  for (const segment of segments) {
    if (cjkLength(segment) > cjkLength(best)) best = segment
  }
  return (best === '' ? body : best).slice(0, 300).trim()
}

/** The keyless engines this bundle can query. */
export const ENGINES = new Map([
  ['bing', { id: 'bing', label: 'Bing', search: bing }],
  ['ddg', { id: 'ddg', label: 'DuckDuckGo', search: duckduckgo }],
  ['baidu', { id: 'baidu', label: 'Baidu', search: baidu }],
])

/** Engine ids in default priority order. */
export const DEFAULT_ENGINES = ['bing', 'ddg', 'baidu']
