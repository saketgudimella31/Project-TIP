import { createRootRouteWithContext, Link, Navigate, Outlet, useMatches } from '@tanstack/react-router'
import { useQuery, type QueryClient } from '@tanstack/react-query'
import { Activity, Database, Home, ListTodo } from 'lucide-react'
import { requirementsApi } from '../lib/requirements-api'

const navigation = [
  { to: '/', label: 'Dashboard', icon: Home },
  { to: '/tasks', label: 'Tasks', icon: ListTodo },
  { to: '/repositories', label: 'Repositories', icon: Database },
  { to: '/metrics', label: 'Metrics', icon: Activity },
] as const

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: RootLayout,
})

export function RootLayout() {
  const isDashboard = useMatches({ select: (matches) => matches.some((match) => match.routeId === '/') })
  const connections = useQuery({
    queryKey: ['connections'],
    queryFn: requirementsApi.connections,
    refetchInterval: 10000,
    refetchOnMount: 'always',
    refetchOnWindowFocus: 'always',
  })
  const verified = connections.isFetchedAfterMount && !connections.isError
    && connections.data?.gateway_connected === true
  const checking = !connections.isFetchedAfterMount && !connections.isError

  return (
    <div className="min-h-screen">
      <nav className="border-b bg-card text-foreground" aria-label="Main navigation">
        <div className="mx-auto flex max-w-screen-2xl flex-wrap items-center gap-x-8 gap-y-3 px-4 py-4 sm:px-8">
          <h1 className="text-xl font-semibold">Test Intelligence Platform</h1>
          <div className="flex flex-wrap gap-2 text-sm">
            {navigation.map(({ to, label, icon: Icon }) => to !== '/' && !verified ? (
              <button key={to} type="button" disabled
                title="Verify AI Gateway on the dashboard to unlock this tab."
                className="inline-flex cursor-not-allowed items-center gap-2 rounded-md px-3 py-2 text-muted-foreground opacity-50">
                <Icon className="h-4 w-4" aria-hidden="true" />{label}
              </button>
            ) : (
              <Link key={to} to={to} activeOptions={{ exact: to === '/' }}
                className="inline-flex items-center gap-2 rounded-md px-3 py-2 transition-colors hover:bg-accent"
                activeProps={{ className: 'bg-secondary text-primary font-semibold' }}>
                <Icon className="h-4 w-4" aria-hidden="true" />{label}
              </Link>
            ))}
          </div>
        </div>
      </nav>
      <main className="mx-auto max-w-screen-2xl px-4 py-8 sm:px-8 lg:py-10">
        {isDashboard || verified ? <Outlet /> : checking
          ? <p role="status">Checking authentication...</p>
          : <Navigate to="/" replace />}
      </main>
    </div>
  )
}