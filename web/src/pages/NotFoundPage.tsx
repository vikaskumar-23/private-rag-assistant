import { Link } from 'react-router'
import { StatePanel } from '../components/StatePanel'

export function NotFoundPage() {
  return (
    <StatePanel kind="empty" title="This page does not exist">
      <Link to="/" className="font-semibold text-ink underline">
        Start a new chat
      </Link>
    </StatePanel>
  )
}
