import { createBrowserRouter, Navigate } from 'react-router'
import { AppShell } from './components/AppShell'
import { ChatRoute } from './pages/ChatPage'
import { NotFoundPage } from './pages/NotFoundPage'

export const router = createBrowserRouter([
  {
    path: '/',
    Component: AppShell,
    children: [
      { index: true, Component: ChatRoute },
      { path: 'chat/:sessionId', Component: ChatRoute },
      // Documents live in the left panel now; old links still work.
      { path: 'documents', element: <Navigate to="/" replace /> },
      { path: 'results', element: <Navigate to="/experiments" replace /> },
      {
        path: 'experiments',
        lazy: async () => ({
          Component: (await import('./pages/ExperimentsPage')).ExperimentsPage,
        }),
      },
      { path: '*', Component: NotFoundPage },
    ],
  },
])
