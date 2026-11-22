/**
 * The keyless multi-engine `WebSearchProvider`.
 *
 * The provider fans one query out to every configured engine in parallel,
 * tolerates any subset of them failing, and merges what comes back. Only a
 * search where no engine produced a single hit is an error: a deployment that
 * can reach one of several keyless channels still has a working search.
 *
 * Latency is bounded by a grace period rather than by the slowest engine: once
 * one engine has produced hits, the others get a fixed window to catch up and
 * are then cancelled. Without it a single unreachable engine — which fails by
 * timeout, not by error — would set every search's duration.
 *
 * @module dsh-advanced-web-search/provider
 */

import { ENGINES } from './engines.js'
import { mergeHits } from './merge.js'

/** Provider id this bundle registers and its own patch selects. */
export const PROVIDER_ID = 'advanced-web-search'

/**
 * Failure raised when a search cannot run at all.
 *
 * The class carries the seam's code vocabulary on `.code` and repeats it at the
 * head of the message. The repetition is deliberate: the tool pipeline attaches
 * structured error metadata only to `HarnessError` instances, and this bundle
 * imports nothing from the harness — so in the model-visible tool result the
 * code survives as message text, not as a structured field.
 */
export class WebSearchError extends Error {
  /**
   * @param message - operator-facing description.
   * @param code - machine-routable code.
   */
  constructor (message, code = 'WEB_PROVIDER_ERROR') {
    super(message)
    this.name = 'WebSearchError'
    this.code = code
  }
}

/**
 * @typedef {object} ProviderOptions
 * @property {string[]} engines - engine ids to query, in priority order.
 * @property {number} defaultMaxResults - sources to return when a request carries no bound.
 * @property {number} timeoutMs - per-engine request timeout.
 * @property {number} graceMs - window granted to slower engines after the first one answers.
 * @property {string} language - `Accept-Language` value sent to every engine.
 * @property {string[]} preferredDomains - hosts promoted ahead of equal-agreement hits.
 * @property {string[]} blockedDomains - hosts dropped outright.
 */

/**
 * Await every engine task, but stop waiting for the stragglers once one engine
 * has answered with hits.
 * @param tasks - one promise per engine; none of them reject.
 * @param graceMs - window granted after the first engine produces hits.
 * @param hardDeadlineMs - absolute bound on the whole search, so an engine that
 *   ignores cancellation cannot hold the tool call open.
 * @param onStop - cancels the engines still in flight.
 * @returns each engine's hits, with an unfinished engine contributing none.
 */
async function withGrace (tasks, graceMs, hardDeadlineMs, onStop) {
  const results = new Array(tasks.length).fill(undefined)
  let remaining = tasks.length
  let graceTimer
  return await new Promise(resolve => {
    const finish = () => {
      clearTimeout(graceTimer)
      clearTimeout(hardDeadline)
      resolve(results.map(hits => hits ?? []))
    }
    const hardDeadline = setTimeout(() => {
      onStop()
      finish()
    }, hardDeadlineMs)
    tasks.forEach((task, index) => {
      void task.then(hits => {
        results[index] = hits
        remaining -= 1
        if (remaining === 0) return finish()
        if (hits.length === 0 || graceTimer !== undefined) return
        graceTimer = setTimeout(() => {
          onStop()
          finish()
        }, graceMs)
      })
    })
  })
}

export class AdvancedWebSearchProvider {
  /** @type {string} */
  id = PROVIDER_ID

  /** @type {ProviderOptions} */
  #options

  /** Per-provider state: the engines' warm-up cookies, shared by every later search. */
  #state = { cookies: {} }

  /**
   * @param options - resolved plugin configuration.
   * @throws {Error} when the options carry no usable engine list.
   */
  constructor (options) {
    if (!Array.isArray(options?.engines) || options.engines.length === 0) {
      throw new Error('AdvancedWebSearchProvider requires a non-empty engines list')
    }
    this.#options = options
  }

  /**
   * The keyless channels need no credential, so this provider is always usable.
   * Makes no network call.
   * @returns true.
   */
  available () {
    return true
  }

  /**
   * Search every configured engine and merge the results.
   * @param request - the query and optional result bound.
   * @param signal - cancellation signal from the caller.
   * @returns merged sources, already capped to the request's bound.
   * @throws {WebSearchError} when no engine produced a hit.
   */
  async search (request, signal) {
    const limit = request.maxResults ?? this.#options.defaultMaxResults
    const controller = new AbortController()
    const failures = []
    const tasks = this.#options.engines.map(async id => {
      // One budget per engine covers its warm-up and its search, and the
      // controller cancels it when the grace window or the hard deadline closes.
      const budget = [controller.signal, AbortSignal.timeout(this.#options.timeoutMs)]
      if (signal !== undefined) budget.push(signal)
      const context = {
        timeoutMs: this.#options.timeoutMs,
        language: this.#options.language,
        state: this.#state,
        signal: AbortSignal.any(budget),
      }
      try {
        return await ENGINES.get(id).search(request.query, context)
      } catch (error) {
        failures.push(`${id}: ${error instanceof Error ? error.message : String(error)}`)
        return []
      }
    })
    const perEngine = await withGrace(
      tasks,
      this.#options.graceMs,
      this.#options.timeoutMs + this.#options.graceMs,
      () => controller.abort(),
    )

    if (signal?.aborted === true) {
      throw new WebSearchError('WEB_ABORTED: search was cancelled by the caller', 'WEB_ABORTED')
    }
    if (perEngine.every(hits => hits.length === 0)) {
      const detail = failures.length === 0 ? 'no engine returned a result' : failures.join('; ')
      throw new WebSearchError(`WEB_PROVIDER_ERROR: no keyless search engine returned results for "${request.query}" (${detail})`)
    }
    return { sources: mergeHits(perEngine, { ...this.#options, limit }), truncated: false }
  }
}
