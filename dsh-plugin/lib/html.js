/**
 * Tolerant HTML text helpers for search-result markup.
 *
 * The engines are parsed with targeted regular expressions rather than a DOM:
 * a DOM parser would be a runtime dependency, and the result containers this
 * module reads are stable enough that a tolerant match degrades to "no results
 * from this engine" instead of a crash. Every helper here must stay total —
 * malformed markup yields `''`, never a throw.
 *
 * @module dsh-advanced-web-search/html
 */

const NAMED_ENTITIES = new Map(Object.entries({
  amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: ' ', ensp: ' ', emsp: ' ',
  thinsp: ' ', shy: '', middot: '·', hellip: '…', mdash: '—', ndash: '–',
  laquo: '«', raquo: '»', ldquo: '“', rdquo: '”', lsquo: '‘', rsquo: '’',
  times: '×', divide: '÷', copy: '©', reg: '®', trade: '™', deg: '°',
  euro: '€', pound: '£', yen: '¥', sect: '§', para: '¶', dagger: '†',
}))

/**
 * Decode the character references search engines emit, including the `&#0183;`
 * separator Bing places between a result's date and its snippet.
 * @param input - markup or text containing character references.
 * @returns the input with references replaced; unknown references are kept verbatim.
 */
export function decodeEntities (input) {
  return input.replace(/&(#x[0-9a-f]+|#[0-9]+|[a-z][a-z0-9]*);/gi, (whole, body) => {
    if (body[0] === '#') {
      const code = body[1] === 'x' || body[1] === 'X'
        ? Number.parseInt(body.slice(2), 16)
        : Number.parseInt(body.slice(1), 10)
      if (!Number.isFinite(code) || code <= 0 || code > 0x10ffff) return whole
      // Bing's separator is the one deliberate remap: U+0183 is not what it means.
      if (code === 0x0183) return '·'
      return String.fromCodePoint(code)
    }
    return NAMED_ENTITIES.get(body.toLowerCase()) ?? whole
  })
}

/**
 * Remove element content that never belongs in a snippet, then remove all tags.
 * @param input - HTML fragment.
 * @returns the fragment's text with tags dropped.
 */
export function stripTags (input) {
  return input
    .replace(/<(script|style|noscript)\b[^>]*>[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<[^>]*>/g, ' ')
}

/**
 * Reduce a fragment to one line of readable text.
 * @param input - HTML fragment.
 * @returns decoded, tag-free, whitespace-collapsed text.
 */
export function textOf (input) {
  return decodeEntities(stripTags(input)).replace(/\s+/g, ' ').trim()
}

/**
 * Cut a page into the blocks that start at each match of `marker`.
 *
 * Each block runs from its own marker to the next one, so a block is read
 * without depending on the container's closing tag — search pages nest the same
 * element names inside result containers, which makes "up to the first closing
 * tag" truncate early.
 * @param html - the page.
 * @param marker - literal substring that starts a block.
 * @param limit - maximum number of blocks to return.
 * @returns the blocks, in page order.
 */
export function blocksBy (html, marker, limit) {
  const blocks = []
  let index = html.indexOf(marker)
  while (index !== -1 && blocks.length < limit) {
    const next = html.indexOf(marker, index + marker.length)
    blocks.push(next === -1 ? html.slice(index) : html.slice(index, next))
    index = next
  }
  return blocks
}

/**
 * Read one attribute value out of a start tag.
 * @param tag - a start tag including its angle brackets.
 * @param name - attribute name, matched case-insensitively and unanchored.
 * @returns the decoded value, or `undefined` when absent.
 */
export function attr (tag, name) {
  const match = new RegExp(`\\b${name}\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s>]+))`, 'i').exec(tag)
  if (match === null) return undefined
  return decodeEntities(match[1] ?? match[2] ?? match[3] ?? '')
}

/**
 * Count CJK characters, used to pick the most content-bearing snippet candidate.
 * @param text - candidate text.
 * @returns the number of Han characters.
 */
export function cjkLength (text) {
  return (text.match(/[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]/g) ?? []).length
}
