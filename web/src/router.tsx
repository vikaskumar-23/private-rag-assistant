import { createBrowserRouter } from 'react-router'
import { AppShell } from './components/AppShell'
import { ChatRoute } from './pages/ChatPage'
import { DocumentsPage } from './pages/DocumentsPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { ResultsPage } from './pages/ResultsPage'

export const router = createBrowserRouter([
  {
    path: '/',
    Component: AppShell,
    children: [
      { index: true, Component: ChatRoute },
      { path: 'chat/:sessionId', Component: ChatRoute },
      { path: 'documents', Component: DocumentsPage },
      { path: 'results', Component: ResultsPage },
      { path: '*', Component: NotFoundPage },
    ],
  },
])
