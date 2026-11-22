/**
 * `dsh-advanced-web-search` — a keyless multi-engine search provider for the
 * harness's web seam.
 *
 * The plugin contributes one `WebSearchProvider` to `ctx.web`; it owns no
 * service and registers nothing else. That is deliberate: the shipped
 * `web_search` tool reaches search through the seam, so a provider is the whole
 * integration surface, and every model-visible aspect of a search (tool schema,
 * rendering, error envelope) stays with the packages that already own it.
 *
 * The bundle patch also points the `web` row's `searchProvider` at this
 * provider, because the base bundle pins a vendor id that a deployment without
 * that vendor's credential cannot resolve.
 *
 * @module dsh-advanced-web-search
 */

import { DEFAULT_ENGINES, ENGINES } from './lib/engines.js'
import { AdvancedWebSearchProvider } from './lib/provider.js'

export { AdvancedWebSearchProvider, PROVIDER_ID, WebSearchError } from './lib/provider.js'

/** Cordis plugin name used by loader diagnostics. */
export const name = 'dsh-advanced-web-search'

/** The web seam this provider registers into. */
export const inject = ['web']

/** Config keys this plugin accepts; anything else is a load-time error. */
const CONFIG_KEYS = ['engines', 'defaultMaxResults', 'timeoutMs', 'graceMs', 'language', 'preferredDomains', 'blockedDomains']

/** Default plugin configuration. */
export const DEFAULT_CONFIG = {
  engines: DEFAULT_ENGINES,
  defaultMaxResults: 10,
  timeoutMs: 12000,
  graceMs: 2000,
  language: 'zh-CN,zh;q=0.9,en;q=0.8',
  preferredDomains: [],
  blockedDomains: [],
}

/**
 * Validate a loader-supplied config into provider options.
 *
 * The plugin declares no `Config` schema on purpose: doing so would import a
 * schema package at a boundary where the plugin's own module resolution is the
 * only guarantee, and a bundle must load on a harness it was not built against.
 * Validation therefore happens here and fails loudly at activation.
 * @param config - the row's `config`, absent when the row has none.
 * @returns the resolved provider options.
 * @throws {Error} when a key is unknown or a value has the wrong type.
 */
export function resolveConfig (config) {
  if (config === undefined || config === null) return { ...DEFAULT_CONFIG }
  if (typeof config !== 'object' || Array.isArray(config)) {
    throw new Error(`${name}: config must be an object`)
  }
  for (const key of Object.keys(config)) {
    if (!CONFIG_KEYS.includes(key)) {
      throw new Error(`${name}: unknown config key "${key}" (accepted: ${CONFIG_KEYS.join(', ')})`)
    }
  }
  const resolved = { ...DEFAULT_CONFIG, ...config }
  if (!Array.isArray(resolved.engines) || resolved.engines.length === 0) {
    throw new Error(`${name}: config.engines must be a non-empty array`)
  }
  for (const engine of resolved.engines) {
    if (!ENGINES.has(engine)) {
      throw new Error(`${name}: unknown engine "${engine}" (available: ${[...ENGINES.keys()].join(', ')})`)
    }
  }
  for (const key of ['defaultMaxResults', 'timeoutMs', 'graceMs']) {
    const value = resolved[key]
    if (typeof value !== 'number' || !Number.isInteger(value) || value < 1) {
      throw new Error(`${name}: config.${key} must be a positive integer`)
    }
  }
  if (typeof resolved.language !== 'string' || resolved.language === '') {
    throw new Error(`${name}: config.language must be a non-empty string`)
  }
  for (const key of ['preferredDomains', 'blockedDomains']) {
    const value = resolved[key]
    if (!Array.isArray(value) || value.some(entry => typeof entry !== 'string')) {
      throw new Error(`${name}: config.${key} must be an array of domain strings`)
    }
  }
  return resolved
}

/**
 * Register the keyless search provider with the web seam.
 * @param ctx - the plugin's context; declares `web` in `inject`.
 * @param config - the row's `config`, absent when the row has none.
 * @returns the registration's disposer.
 */
export function apply (ctx, config) {
  const options = resolveConfig(config)
  return ctx.web.registerSearchProvider(new AdvancedWebSearchProvider(options))
}
