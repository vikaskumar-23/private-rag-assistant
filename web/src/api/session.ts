/** Sign-in state for the hosted copy. The access token lives only in memory; the refresh token
 * is an httpOnly cookie the browser sends to /api/auth (same site, through the Vercel rewrite). */

const VISITOR_KEY = 'privaterag-visitor'
let token: string | null = null
let email: string | null = null
let password = false
let changes = 0 // of the session, to notice one that happens during a refresh
const listeners = new Set<() => void>()

export function visitorId(): string {
  let id = localStorage.getItem(VISITOR_KEY)
  if (!id) {
    id = crypto.randomUUID()
    localStorage.setItem(VISITOR_KEY, id)
  }
  return id
}

export function authHeaders(): Record<string, string> {
  return { 'X-Visitor': visitorId(), ...(token ? { Authorization: `Bearer ${token}` } : {}) }
}

export function currentUser(): string | null {
  return email
}

/** False for an account that only signs in with Google. */
export function hasPassword(): boolean {
  return password
}

export function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function set(next: { access_token: string; email: string; has_password: boolean } | null) {
  changes += 1
  token = next?.access_token ?? null
  email = next?.email ?? null
  password = next?.has_password ?? false
  listeners.forEach((l) => l())
}

async function post(path: string, body?: unknown, auth = false): Promise<Response> {
  return fetch(path, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-PrivateRAG': '1',
      ...(auth ? authHeaders() : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    credentials: 'same-origin',
  })
}

async function refused(response: Response): Promise<never> {
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null
  const detail = body?.detail
  if (typeof detail === 'string') throw new Error(detail)
  const { code, message, can_replace } = (detail ?? {}) as {
    code?: string
    message?: string
    can_replace?: boolean
  }
  if (code === 'link_required') throw new LinkRequired(message, can_replace)
  throw new Error(message ?? 'Something went wrong. Try again.')
}

export async function signIn(kind: 'login' | 'signup', address: string, password: string) {
  const response = await post(`/api/auth/${kind}`, { email: address, password })
  if (!response.ok) await refused(response)
  set(await response.json())
}

/** A password account already uses this email; its password is needed once to add Google to it.
 * With `canReplace` the owner of the email can remove that password instead. */
export class LinkRequired extends Error {
  canReplace: boolean
  constructor(message?: string, canReplace = false) {
    super(message)
    this.canReplace = canReplace
  }
}

export type GoogleLink = { link_password: string } | { replace_password: true }

/** The id Google's button needs; empty if Google sign-in is off or the server cannot be reached. */
export async function googleClientId(): Promise<string> {
  try {
    const response = await fetch('/api/auth/config')
    if (!response.ok) return ''
    return ((await response.json()) as { google_client_id: string }).google_client_id
  } catch {
    return ''
  }
}

export async function signInWithGoogle(credential: string, link?: GoogleLink) {
  const response = await post('/api/auth/google', { credential, ...link })
  if (!response.ok) await refused(response)
  set(await response.json())
}

/** False if there is no new token. Only a refused cookie (401) ends the session: a server or
 * network that fails for a moment must not sign anyone out. */
export async function refresh(): Promise<boolean> {
  const before = changes
  try {
    const response = await post('/api/auth/refresh')
    const next = response.ok ? await response.json() : null
    // Signed in or out meanwhile: this answer is about the old session.
    if (changes !== before) return token !== null
    if (next || response.status === 401) set(next)
    return response.ok
  } catch {
    return false
  }
}

export async function signOut() {
  await post('/api/auth/logout').catch(() => undefined)
  set(null)
}

/** `credential` is a new Google token, for an account without a password. */
export async function deleteAccount(confirm: { password: string } | { credential: string }) {
  const send = () =>
    fetch('/api/auth/account', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json', 'X-PrivateRAG': '1', ...authHeaders() },
      body: JSON.stringify(confirm),
      credentials: 'same-origin',
    })
  let response = await send()
  if (response.status === 401 && (await refresh())) response = await send()
  if (!response.ok) await refused(response)
  set(null)
}
