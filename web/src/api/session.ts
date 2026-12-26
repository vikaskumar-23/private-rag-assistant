/** Sign-in state for the hosted copy. The access token lives only in memory; the refresh token
 * is an httpOnly cookie the browser sends to /api/auth (same site, through the Vercel rewrite). */

const VISITOR_KEY = 'privaterag-visitor'
let token: string | null = null
let email: string | null = null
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

export function subscribe(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

function set(next: { access_token: string; email: string } | null) {
  token = next?.access_token ?? null
  email = next?.email ?? null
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

async function detail(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown }
    if (typeof body.detail === 'string') return body.detail
  } catch {
    // fall through
  }
  return 'Something went wrong. Try again.'
}

export async function signIn(kind: 'login' | 'signup', address: string, password: string) {
  const response = await post(`/api/auth/${kind}`, { email: address, password })
  if (!response.ok) throw new Error(await detail(response))
  set(await response.json())
}

export async function refresh(): Promise<boolean> {
  try {
    const response = await post('/api/auth/refresh')
    if (!response.ok) return false
    set(await response.json())
    return true
  } catch {
    return false
  }
}

export async function signOut() {
  await post('/api/auth/logout').catch(() => undefined)
  set(null)
}

export async function deleteAccount(password: string) {
  const send = () =>
    fetch('/api/auth/account', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json', 'X-PrivateRAG': '1', ...authHeaders() },
      body: JSON.stringify({ password }),
      credentials: 'same-origin',
    })
  let response = await send()
  if (response.status === 401 && (await refresh())) response = await send()
  if (!response.ok) throw new Error(await detail(response))
  set(null)
}
