import type { ApiClient } from './client'
import { createHttpClient } from './http'

export { ApiError } from './client'
export type { ApiClient } from './client'
export * from './types'

/** The recorded demo (step 17) and the hosted copy (step 14) set these at build time. */
export const isShowcase = false
export const isHosted = false

export const api: ApiClient = createHttpClient(
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8101',
)
