import { createRootRouteWithContext, Link, Navigate, Outlet, useMatches } from '@tanstack/react-router'
import { useQuery, type QueryClient } from '@tanstack/react-query'
import { Activity, FileText, ListTodo, Play, Workflow } from 'lucide-react'
import { requirementsApi } from '../lib/requirements-api'

const navigation = [
  { to: '/', label: 'Start Analysis', icon: Play },
  { to: '/repositories', label: 'Requirements', icon: FileText },
  { to: '/tasks', label: 'Tasks', icon: ListTodo },
  { to: '/metrics', label: 'Metrics', icon: Activity },
] as const

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  component: RootLayout,
})

export function RootLayout() {
  const isDashboard = useMatches({ select: (matches) => matches.some((match) => match.routeId === '/') })
  const isRequirements = useMatches({
    select: (matches) => matches.some((match) => match.routeId === '/repositories' || match.routeId === '/requirements'),
  })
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
      <nav className="border-b border-t-[3px] border-t-brand-orange bg-card text-foreground" aria-label="Main navigation">
        <div className="mx-auto flex w-full max-w-none flex-wrap items-center justify-between gap-x-8 gap-y-4 px-5 py-4 sm:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-primary text-primary-foreground" aria-hidden="true"><Workflow className="h-6 w-6" /></span>
            <h1 className="text-xl font-semibold">Quality Engineering Studio</h1>
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
            {navigation.map(({ to, label, icon: Icon }) => to !== '/' && !verified ? (
              <button key={to} type="button" disabled
                title="Verify AI Gateway on Start Analysis to unlock this tab."
                className="inline-flex min-h-11 cursor-not-allowed items-center gap-2 border-b-2 border-transparent px-2 py-2 text-muted-foreground opacity-50">
                <Icon className="h-4 w-4" aria-hidden="true" />{label}
              </button>
            ) : (
              <Link key={to} to={to} activeOptions={{ exact: to === '/' }}
                inactiveProps={to === '/repositories' && isRequirements ? { 'aria-current': 'page' } : undefined}
                className="inline-flex min-h-11 items-center gap-2 border-b-2 border-transparent px-2 py-2 text-muted-foreground transition-colors hover:border-input hover:text-foreground aria-[current=page]:border-primary aria-[current=page]:font-semibold aria-[current=page]:text-primary">
                <Icon className="h-4 w-4" aria-hidden="true" />{label}
              </Link>
            ))}
          </div>
        </div>
      </nav>
      <main className="mx-auto w-full max-w-none px-5 py-8 sm:px-8 lg:py-10">
        {isDashboard || verified ? <Outlet /> : checking
          ? <p role="status">Checking authentication...</p>
          : <Navigate to="/" replace />}
      </main>
    </div>
  )
}