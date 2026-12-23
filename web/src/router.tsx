import { createBrowserRouter } from 'react-router'
import { AppShell } from './components/AppShell'
import { ChatRoute } from './pages/ChatPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { NotFoundPage } from './pages/NotFoundPage'

export const router = createBrowserRouter([
  {
    path: '/',
    Component: AppShell,
    children: [
      { index: true, Component: ChatRoute },
      { path: 'chat/:sessionId', Component: ChatRoute },
      { path: 'documents', Component: DocumentsPage },
      {
        path: 'results',
        // Loaded on demand: the charts library is most of the bundle.
        lazy: async () => ({ Component: (await import('./pages/ResultsPage')).ResultsPage }),
      },
      { path: '*', Component: NotFoundPage },
    ],
  },
])
