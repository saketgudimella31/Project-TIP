import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowRight, Home, LockKeyhole } from 'lucide-react'
import { Button } from '../components/ui/button'
import { errorMessage, requirementsApi } from '../lib/requirements-api'
import { platformApi } from '../lib/platform-api'
import { ConnectionSettings } from '../components/connection-settings'

export const Route = createFileRoute('/')({ component: Dashboard })

export function Dashboard() {
  const connections = useQuery({
    queryKey: ['connections'],
    queryFn: requirementsApi.connections,
    refetchInterval: 10000,
  })
  const canOpenWizard = !connections.isError && connections.data?.gateway_connected === true
  const health = useQuery({
    queryKey: ['health'],
    queryFn: platformApi.health,
    refetchInterval: 10000,
  })
  return <div className="page-frame space-y-6">
    <header className="page-header items-center">
      <div className="space-y-3">
        <h2 className="page-title flex items-center gap-3"><Home className="h-7 w-7 shrink-0 text-primary" aria-hidden="true" />Dashboard</h2>
        <p id="wizard-access-status" className="flex items-center gap-2 text-base text-muted-foreground" role="status">
          <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${canOpenWizard ? 'bg-emerald-600' : 'bg-muted-foreground'}`} />
          {connections.isError ? 'Connection status unavailable.' : connections.isPending
            ? 'Checking AI Gateway connection...' : canOpenWizard ? 'AI Gateway verified.' : 'AI Gateway verification required.'}
        </p>
      </div>
      {canOpenWizard ? <Link to="/repositories" search={{ task: undefined }}
        aria-describedby="wizard-access-status"
        className="inline-flex min-h-13 items-center justify-center gap-3 rounded-md bg-primary px-6 py-3 text-center text-base font-semibold text-primary-foreground transition-colors hover:bg-primary/90">
        Open requirements wizard<ArrowRight className="h-5 w-5 shrink-0" aria-hidden="true" />
      </Link> : <Button type="button" disabled aria-describedby="wizard-access-status" className="min-h-13 gap-3 px-6 py-3 text-base">
        <LockKeyhole className="h-5 w-5 shrink-0" aria-hidden="true" />Open requirements wizard
      </Button>}
    </header>
    {health.isError && <p role="alert">{errorMessage(health.error)}</p>}
    <ConnectionSettings />
    <footer className="flex flex-wrap justify-between gap-3 border-t pt-5 text-xs tabular-nums text-muted-foreground">
      <span>Version: {health.data?.version ?? 'Not available'}</span>
      <span>Last updated: {health.dataUpdatedAt ? new Date(health.dataUpdatedAt).toLocaleString() : 'Waiting for backend'}</span>
    </footer>
  </div>
}
