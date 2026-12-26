import type { ApiClient } from './client'
import { createHttpClient } from './http'
import { authHeaders, refresh } from './session'

export { ApiError } from './client'
export type { ApiClient } from './client'
export * from './types'

/** The recorded demo (step 17) sets this at build time. */
export const isShowcase = false

/** Built with VITE_HOSTED=1 for the copy on a rented server: accounts, same-site /api rewrite. */
export const isHosted = import.meta.env.VITE_HOSTED === '1'

export const api: ApiClient = isHosted
  ? createHttpClient('', { headers: authHeaders, onUnauthorized: refresh })
  : createHttpClient(import.meta.env.VITE_API_BASE_URL || 'http://localhost:8101')
