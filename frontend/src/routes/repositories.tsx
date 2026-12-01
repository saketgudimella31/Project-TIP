import { createFileRoute, Navigate } from '@tanstack/react-router'
import { RequirementsPanel } from './requirements'

export const Route = createFileRoute('/repositories')({
  validateSearch: (search: Record<string, unknown>) => ({
    task: typeof search.task === 'string' ? search.task : undefined,
  }),
  component: Repositories,
})

function Repositories() {
  const { task } = Route.useSearch()
  const navigate = Route.useNavigate()
  if (task) return <Navigate to="/requirements" search={{ task }} replace />
  return <RequirementsPanel
    onTaskChange={(taskId, automatically) => {
      void navigate({ to: '/requirements', search: { task: taskId, download: automatically || undefined } })
    }}
  />
}