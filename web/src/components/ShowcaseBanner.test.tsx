import { render, screen } from '@testing-library/react'
import { ShowcaseBanner } from './ShowcaseBanner'

test('without a public repository there is no source link', () => {
  render(<ShowcaseBanner repoUrl="" />)
  expect(screen.getByText(/recorded demo/i)).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: /source/i })).not.toBeInTheDocument()
})

test('with a public repository the banner links to it', () => {
  render(<ShowcaseBanner repoUrl="https://github.com/example/privaterag" />)
  expect(screen.getByRole('link', { name: /source/i })).toHaveAttribute(
    'href',
    'https://github.com/example/privaterag',
  )
})

test('the recorded demo links to the live copy', () => {
  render(<ShowcaseBanner repoUrl="" />)
  expect(screen.getByRole('link', { name: 'Try the live copy' })).toHaveAttribute(
    'href',
    'https://privaterag-app.vercel.app',
  )
})
