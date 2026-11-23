import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import { Toaster } from 'sonner'
import { Layout } from './components/Layout'
import './index.css'
import { ClientsPage } from './pages/ClientsPage'
import { DashboardPage } from './pages/DashboardPage'
import { InterviewPage } from './pages/InterviewPage'
import { NewStoryPage } from './pages/NewStoryPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { SeriesListPage } from './pages/SeriesListPage'
import { SeriesPage } from './pages/SeriesPage'
import { StoriesPage } from './pages/StoriesPage'
import { SoundsPage } from './pages/SoundsPage'
import { StoryPage } from './pages/StoryPage'
import { WorkersPage } from './pages/WorkersPage'

const queryClient = new QueryClient({
  defaultOptions: { queries: { staleTime: 5_000, retry: 1, refetchOnWindowFocus: true } },
})

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: '/', element: <DashboardPage /> },
      { path: '/nova', element: <NewStoryPage /> },
      { path: '/entrevistas/:ref', element: <InterviewPage /> },
      { path: '/historias', element: <StoriesPage /> },
      { path: '/historias/:ref', element: <StoryPage /> },
      { path: '/series', element: <SeriesListPage /> },
      { path: '/series/:ref', element: <SeriesPage /> },
      { path: '/sons', element: <SoundsPage /> },
      { path: '/clientes', element: <ClientsPage /> },
      { path: '/workers', element: <WorkersPage /> },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
      <Toaster position="bottom-right" richColors closeButton />
    </QueryClientProvider>
  </StrictMode>,
)
