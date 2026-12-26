import { render, screen } from '@testing-library/react'
import { ShowcaseBanner } from './ShowcaseBanner'

test('without a public repository there is no source link and no clone instruction', () => {
  render(<ShowcaseBanner repoUrl="" />)
  expect(screen.getByText(/this is a recorded demo/i)).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: /source/i })).not.toBeInTheDocument()
  expect(screen.queryByText(/clone/i)).not.toBeInTheDocument()
})

test('with a public repository the banner links to it', () => {
  render(<ShowcaseBanner repoUrl="https://github.com/example/privaterag" />)
  expect(screen.getByText(/clone the repo to run it/i)).toBeInTheDocument()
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
