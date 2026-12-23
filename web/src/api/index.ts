import type { ApiClient } from './client'
import { createHttpClient } from './http'
import { createShowcaseClient, loadBundledResults, type ShowcaseFixtures } from './showcase'

export { ApiError } from './client'
export type { ApiClient } from './client'
export * from './types'

/** Built with VITE_SHOWCASE=1 for the public demo: no backend, recorded fixtures. */
export const isShowcase = import.meta.env.VITE_SHOWCASE === '1'

export const api: ApiClient = isShowcase
  ? createShowcaseClient(
      async () =>
        (await import('../showcase/fixtures.json')).default as unknown as ShowcaseFixtures,
      loadBundledResults,
    )
  : createHttpClient(import.meta.env.VITE_API_BASE_URL || 'http://localhost:8101')
