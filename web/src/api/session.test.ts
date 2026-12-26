import { authHeaders, currentUser, deleteAccount, refresh, signIn, signOut } from './session'

const ok = (body: unknown) => new Response(JSON.stringify(body), { status: 200 })

beforeEach(() => {
  localStorage.clear()
  vi.restoreAllMocks()
})

test('every request carries a stable visitor id, and the token once signed in', async () => {
  const first = authHeaders()['X-Visitor']
  expect(first).toMatch(/^[0-9a-f-]{36}$/)
  expect(authHeaders()['X-Visitor']).toBe(first)
  expect(authHeaders().Authorization).toBeUndefined()

  vi.spyOn(globalThis, 'fetch').mockResolvedValue(ok({ access_token: 'abc', email: 'a@b.co' }))
  await signIn('login', 'a@b.co', 'correct horse')
  expect(authHeaders().Authorization).toBe('Bearer abc')
  expect(currentUser()).toBe('a@b.co')
})

test('refresh uses the cookie and signing out forgets the token', async () => {
  vi.spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(ok({ access_token: 'fresh', email: 'a@b.co' }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
  expect(await refresh()).toBe(true)
  expect(authHeaders().Authorization).toBe('Bearer fresh')
  await signOut()
  expect(authHeaders().Authorization).toBeUndefined()
  expect(currentUser()).toBeNull()
})

test('a failed refresh reports false instead of throwing', async () => {
  vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('{}', { status: 401 }))
  expect(await refresh()).toBe(false)
})

test('deleting the account with an expired token gets a fresh one first', async () => {
  const fetchMock = vi
    .spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(new Response('{}', { status: 401 }))
    .mockResolvedValueOnce(ok({ access_token: 'fresh', email: 'a@b.co' }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
  await deleteAccount('correct horse')
  expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
    '/api/auth/account',
    '/api/auth/refresh',
    '/api/auth/account',
  ])
  expect(currentUser()).toBeNull()
})
