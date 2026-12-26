import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { Sidebar } from './Sidebar'

vi.mock('../api', () => ({
  isHosted: true,
  isShowcase: false,
  api: { health: async () => ({ ollama: true }) },
}))
vi.mock('../hooks/useDocuments', () => ({
  useDocuments: () => ({ documents: [], progress: null, error: null }),
}))
vi.mock('../hooks/useSessions', () => ({
  useSessions: () => ({
    sessions: [{ id: 's', title: 'Passwords', created_at: '2026-12-26T00:00:00Z' }],
    error: null,
    remove: async () => {
      throw new Error('Cannot reach the PrivateRAG API at this site.')
    },
  }),
}))

afterEach(() => vi.restoreAllMocks())

test('a chat that could not be deleted says so', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  render(
    <MemoryRouter>
      <Sidebar open />
    </MemoryRouter>,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Delete chat Passwords' }))
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'The chat was not deleted: Cannot reach the PrivateRAG API at this site.',
  )
})
