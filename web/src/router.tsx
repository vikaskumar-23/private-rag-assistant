import { createBrowserRouter } from 'react-router'
import { AppShell } from './components/AppShell'
import { ChatRoute } from './pages/ChatPage'
import { ExperimentsPage } from './pages/ExperimentsPage'
import { NotFoundPage } from './pages/NotFoundPage'

export const router = createBrowserRouter([
  {
    path: '/',
    Component: AppShell,
    children: [
      { index: true, Component: ChatRoute },
      { path: 'chat/:sessionId', Component: ChatRoute },
      { path: 'experiments', Component: ExperimentsPage },
      { path: '*', Component: NotFoundPage },
    ],
  },
])
