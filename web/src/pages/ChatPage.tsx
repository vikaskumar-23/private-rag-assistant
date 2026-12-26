import { StatePanel } from '../components/StatePanel'

/** Step 01: the shell only. The chat arrives with step 03. */
export function ChatRoute() {
  return (
    <StatePanel kind="empty" title="Chat with your documents">
      The chat appears here after step 03.
    </StatePanel>
  )
}
