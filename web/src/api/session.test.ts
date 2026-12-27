import {
  authHeaders,
  currentUser,
  deleteAccount,
  googleClientId,
  hasPassword,
  LinkRequired,
  refresh,
  signIn,
  signInWithGoogle,
  signOut,
} from './session'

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
  await deleteAccount({ password: 'correct horse' })
  expect(fetchMock.mock.calls.map((c) => c[0])).toEqual([
    '/api/auth/account',
    '/api/auth/refresh',
    '/api/auth/account',
  ])
  expect(currentUser()).toBeNull()
})

test('signing in with Google starts the same kind of session', async () => {
  const body = { access_token: 'abc', email: 'a@b.co', has_password: false }
  const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(ok(body))
  await signInWithGoogle('google-token')
  expect(JSON.parse(fetchMock.mock.calls[0]![1]!.body as string)).toEqual({
    credential: 'google-token',
  })
  expect(authHeaders().Authorization).toBe('Bearer abc')
  expect(hasPassword()).toBe(false)
})

test('Google sign-in tells a needed password apart from other refusals', async () => {
  const refusal = (detail: unknown) => new Response(JSON.stringify({ detail }), { status: 409 })
  vi.spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(refusal({ code: 'link_required', message: 'exists', can_replace: true }))
    .mockResolvedValueOnce(refusal({ code: 'email_taken', message: 'Another Google account.' }))
  const needed = await signInWithGoogle('t').catch((err: unknown) => err)
  expect(needed).toBeInstanceOf(LinkRequired)
  expect((needed as LinkRequired).canReplace).toBe(true)
  await expect(signInWithGoogle('t')).rejects.toThrow('Another Google account.')
})

test('no client id is the same as Google sign-in being off', async () => {
  vi.spyOn(globalThis, 'fetch')
    .mockResolvedValueOnce(ok({ google_client_id: 'client-1' }))
    .mockResolvedValueOnce(new Response('{}', { status: 404 }))
    .mockRejectedValueOnce(new TypeError('offline'))
  expect(await googleClientId()).toBe('client-1')
  expect(await googleClientId()).toBe('')
  expect(await googleClientId()).toBe('')
})

async function signedIn(token: string) {
  vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(ok({ access_token: token, email: 'a@b.co' }))
  await signIn('login', 'a@b.co', 'correct horse')
}

test('a session that was ended elsewhere is forgotten, one the server cannot check is kept', async () => {
  await signedIn('kept')
  const fetchMock = vi.spyOn(globalThis, 'fetch')
  fetchMock.mockResolvedValueOnce(new Response('{}', { status: 503 }))
  expect(await refresh()).toBe(false)
  fetchMock.mockRejectedValueOnce(new TypeError('offline'))
  expect(await refresh()).toBe(false)
  expect(authHeaders().Authorization).toBe('Bearer kept')
  fetchMock.mockResolvedValueOnce(new Response('{}', { status: 401 }))
  expect(await refresh()).toBe(false)
  expect(authHeaders().Authorization).toBeUndefined()
  expect(currentUser()).toBeNull()
})

test('a late refresh answer changes neither a newer sign-in nor a sign-out', async () => {
  let answer: (response: Response) => void = () => {}
  const fetchMock = vi.spyOn(globalThis, 'fetch')
  const slowRefresh = () => {
    fetchMock.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
    return refresh()
  }
  let pending = slowRefresh()
  await signedIn('new')
  answer(new Response('{}', { status: 401 }))
  expect(await pending).toBe(true)
  expect(authHeaders().Authorization).toBe('Bearer new')

  pending = slowRefresh()
  fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }))
  await signOut()
  answer(ok({ access_token: 'old', email: 'a@b.co' }))
  expect(await pending).toBe(false)
  expect(currentUser()).toBeNull()
})
