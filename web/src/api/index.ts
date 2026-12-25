import type { ApiClient } from './client'
import { createHttpClient } from './http'
import { authHeaders, refresh } from './session'
import { createShowcaseClient, loadBundledResults, type ShowcaseFixtures } from './showcase'

export { ApiError } from './client'
export type { ApiClient } from './client'
export * from './types'

/** Built with VITE_SHOWCASE=1 for the public demo: no backend, recorded fixtures. */
export const isShowcase = import.meta.env.VITE_SHOWCASE === '1'

/** Built with VITE_HOSTED=1 for the copy on a rented server: accounts, same-site /api rewrite. */
export const isHosted = import.meta.env.VITE_HOSTED === '1'

export const api: ApiClient = isShowcase
  ? createShowcaseClient(
      async () =>
        (await import('../showcase/fixtures.json')).default as unknown as ShowcaseFixtures,
      loadBundledResults,
    )
  : isHosted
    ? createHttpClient('', { headers: authHeaders, onUnauthorized: refresh })
    : createHttpClient(import.meta.env.VITE_API_BASE_URL || 'http://localhost:8101')
