import { fireEvent, render, screen } from '@testing-library/react'
import * as session from '../api/session'
import { AccountMenu } from './AccountMenu'

beforeEach(() => vi.restoreAllMocks())

test('signed out: the dialog signs in with email and password and says a lost password is gone', async () => {
  const signIn = vi.spyOn(session, 'signIn').mockResolvedValue(undefined)
  render(<AccountMenu onChange={() => {}} />)
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
  expect(
    screen.getByText(/rented server.*sample or public.*cannot be recovered/),
  ).toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'a@b.co' } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'correct horse' } })
  fireEvent.click(screen.getByRole('button', { name: 'Sign in to your account' }))
  await vi.waitFor(() => expect(signIn).toHaveBeenCalledWith('login', 'a@b.co', 'correct horse'))
})

test('signed in: shows the email and offers sign out', () => {
  vi.spyOn(session, 'currentUser').mockReturnValue('a@b.co')
  render(<AccountMenu onChange={() => {}} />)
  expect(screen.getByText('a@b.co')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument()
})
