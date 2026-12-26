import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'
import './index.css'
import { router } from './router'

async function start() {
  // The hosted copy restores a signed-in session from its refresh cookie before the first paint.
  if (import.meta.env.VITE_HOSTED === '1') await (await import('./api/session')).refresh()
  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <RouterProvider router={router} />
    </StrictMode>,
  )
}

void start()
