import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import type { Mock } from 'vitest'
import * as session from '../api/session'
import { AccountMenu } from './AccountMenu'

type Options = { theme: string; width: number }

let resized: () => void
let renderButton: Mock<(slot: HTMLElement, options: Options) => void>
let initialize: Mock<
  (config: { client_id: string; callback: (r: { credential: string }) => void }) => void
>
let width: number
let answer: (credential: string) => void

vi.stubGlobal(
  'ResizeObserver',
  class {
    constructor(callback: () => void) {
      resized = callback
    }
    observe() {
      resized()
    }
    disconnect() {}
  },
)

/** What Google's script does when it loads: it defines window.google and draws into our slot. */
function loadGoogle() {
  window.google = { accounts: { id: { initialize, renderButton } } } as never
  document
    .querySelector('script[src="https://accounts.google.com/gsi/client"]')!
    .dispatchEvent(new Event('load'))
}

beforeEach(() => {
  vi.restoreAllMocks()
  width = 238
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockImplementation(() => width)
  renderButton = vi.fn((slot: HTMLElement) => {
    slot.innerHTML = '<div role="button">Continue with Google</div>'
  })
  answer ??= () => {}
  initialize = vi.fn((config) => {
    answer = (credential) => config.callback({ credential })
  })
})

afterEach(() => {
  document.querySelectorAll('script').forEach((s) => s.remove())
  delete window.google
  delete document.documentElement.dataset.theme
})

async function openDialog(clientId = 'client-1', onChange = () => {}) {
  vi.spyOn(session, 'googleClientId').mockResolvedValue(clientId)
  render(<AccountMenu onChange={onChange} />)
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  await act(async () => {})
}

const googleButton = () => screen.queryByRole('button', { name: 'Continue with Google' })

test('nothing about Google is shown or loaded while it is turned off', async () => {
  await openDialog('')
  expect(document.querySelector('script')).toBeNull()
  expect(screen.queryByText(/Google/)).toBeNull()
})

test('nothing about Google is shown if its script does not load', async () => {
  await openDialog()
  await act(async () => {
    document.querySelector('script')!.dispatchEvent(new Event('error'))
  })
  expect(screen.queryByText(/Google/)).toBeNull()
  expect(screen.getByLabelText('Password')).toBeInTheDocument()
})

test('the button is as wide as its box, in both views, and follows a change of size', async () => {
  document.documentElement.dataset.theme = 'dark'
  await openDialog()
  await act(async () => loadGoogle())
  expect(googleButton()).toBeInTheDocument()
  expect(screen.getByText(/We store your Google account id and email/)).toBeInTheDocument()
  expect(renderButton.mock.lastCall![1]).toMatchObject({ width: 238, theme: 'filled_black' })
  const drawn = renderButton.mock.calls.length
  act(() => resized())
  expect(renderButton).toHaveBeenCalledTimes(drawn) // same width: not drawn again
  width = 600
  act(() => resized())
  expect(renderButton.mock.lastCall![1].width).toBe(400) // the widest Google draws
  fireEvent.click(screen.getByRole('button', { name: /Create an account/ }))
  expect(googleButton()).toBeInTheDocument()
})

test('a Google answer signs in', async () => {
  const signIn = vi.spyOn(session, 'signInWithGoogle').mockResolvedValue(undefined)
  const onChange = vi.fn()
  await openDialog('client-1', onChange)
  await act(async () => loadGoogle())
  await act(async () => answer('token-1'))
  expect(signIn).toHaveBeenCalledWith('token-1')
  expect(onChange).toHaveBeenCalled()
})

test('an existing password account is linked after its password is typed', async () => {
  const signIn = vi
    .spyOn(session, 'signInWithGoogle')
    .mockRejectedValueOnce(new session.LinkRequired())
    .mockRejectedValueOnce(new Error('Wrong password'))
    .mockResolvedValue(undefined)
  const onChange = vi.fn()
  await openDialog('client-1', onChange)
  await act(async () => loadGoogle())
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'half typed' } })
  await act(async () => answer('token-1'))
  expect(screen.getByRole('heading', { name: 'Link your Google account' })).toBeInTheDocument()
  expect(screen.queryByLabelText('Email')).toBeNull()
  expect(googleButton()).toBeNull()
  expect(screen.queryByRole('button', { name: /Remove password/ })).toBeNull()
  const password = screen.getByLabelText('Password')
  expect(password).toHaveValue('')
  expect(password).toHaveFocus()
  fireEvent.change(password, { target: { value: 'wrong horse' } })
  fireEvent.click(screen.getByRole('button', { name: 'Link and sign in' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Wrong password')
  expect(onChange).not.toHaveBeenCalled()
  fireEvent.change(password, { target: { value: 'correct horse' } })
  fireEvent.click(screen.getByRole('button', { name: 'Link and sign in' }))
  await waitFor(() => expect(onChange).toHaveBeenCalled())
  expect(signIn).toHaveBeenLastCalledWith('token-1', { link_password: 'correct horse' })
})

test('the owner of the email can remove a password someone else set', async () => {
  const signIn = vi
    .spyOn(session, 'signInWithGoogle')
    .mockRejectedValueOnce(new session.LinkRequired('exists', true))
    .mockResolvedValue(undefined)
  const onChange = vi.fn()
  await openDialog('client-1', onChange)
  await act(async () => loadGoogle())
  await act(async () => answer('token-1'))
  fireEvent.click(screen.getByRole('button', { name: 'Remove password and sign in' }))
  await waitFor(() => expect(onChange).toHaveBeenCalled())
  expect(signIn).toHaveBeenLastCalledWith('token-1', { replace_password: true })
})

describe('deleting an account', () => {
  beforeEach(() => {
    vi.spyOn(session, 'currentUser').mockReturnValue('a@b.co')
    vi.spyOn(session, 'googleClientId').mockResolvedValue('client-1')
  })

  test('without a password it is confirmed with Google', async () => {
    vi.spyOn(session, 'hasPassword').mockReturnValue(false)
    const prompt = vi.spyOn(window, 'prompt')
    const remove = vi
      .spyOn(session, 'deleteAccount')
      .mockRejectedValueOnce(new Error('Confirm with the Google account you sign in with'))
      .mockResolvedValue(undefined)
    const onChange = vi.fn()
    render(<AccountMenu onChange={onChange} />)
    fireEvent.click(screen.getByRole('button', { name: 'Delete account' }))
    await act(async () => {})
    await act(async () => loadGoogle())
    expect(prompt).not.toHaveBeenCalled()
    expect(remove).not.toHaveBeenCalled()
    await act(async () => answer('token-of-another-account'))
    expect(screen.getByRole('alert')).toHaveTextContent('Confirm with the Google account')
    expect(onChange).not.toHaveBeenCalled()
    await act(async () => answer('token-1'))
    expect(remove).toHaveBeenLastCalledWith({ credential: 'token-1' })
    expect(onChange).toHaveBeenCalled()
  })

  test('without a password it says so when Google does not load', async () => {
    vi.spyOn(session, 'hasPassword').mockReturnValue(false)
    render(<AccountMenu onChange={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Delete account' }))
    await act(async () => {})
    await act(async () => {
      document.querySelector('script')!.dispatchEvent(new Event('error'))
    })
    expect(screen.getByText(/Google sign-in did not load/)).toBeInTheDocument()
  })

  test('with a password it asks for the password', async () => {
    vi.spyOn(session, 'hasPassword').mockReturnValue(true)
    vi.spyOn(window, 'prompt').mockReturnValue('correct horse')
    const remove = vi.spyOn(session, 'deleteAccount').mockResolvedValue(undefined)
    render(<AccountMenu onChange={() => {}} />)
    fireEvent.click(screen.getByRole('button', { name: 'Delete account' }))
    await waitFor(() => expect(remove).toHaveBeenCalledWith({ password: 'correct horse' }))
  })
})
