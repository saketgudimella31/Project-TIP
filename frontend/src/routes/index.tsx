import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowRight, LockKeyhole, Play } from 'lucide-react'
import { Button } from '../components/ui/button'
import { errorMessage, requirementsApi } from '../lib/requirements-api'
import { platformApi } from '../lib/platform-api'
import { ConnectionSettings } from '../components/connection-settings'
import { ErrorNotice } from '../components/ui/error-notice'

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
    <header className="page-header">
      <div>
        <h2 className="page-title flex items-center gap-3"><Play className="h-7 w-7 shrink-0 text-primary" aria-hidden="true" />Start an Analysis</h2>
        <p className="page-description">Start an analysis from source code, supporting evidence, or both.</p>
      </div>
    </header>
    {health.isError && !connections.isError && <ErrorNotice title="Backend status unavailable" details={errorMessage(health.error)}>
      <p>Check that the backend is running. The status will refresh automatically.</p>
    </ErrorNotice>}
    <ConnectionSettings />
    <section aria-label="Requirements wizard access" className="flex flex-wrap items-center justify-between gap-4 rounded-lg border bg-card p-5">
        <p id="wizard-access-status" className="flex items-start gap-2 text-sm text-muted-foreground" role="status">
          <span aria-hidden="true" className={`mt-2 h-2 w-2 shrink-0 rounded-full ${canOpenWizard ? 'bg-emerald-600' : 'bg-muted-foreground'}`} />
          {connections.isError ? 'Connection status unavailable.' : connections.isPending
            ? 'Checking AI Gateway connection...' : canOpenWizard
              ? 'Ready to generate requirements.' : 'AI Gateway verification required.'}
        </p>
      {canOpenWizard ? <Link to="/repositories" search={{ task: undefined }}
        aria-describedby="wizard-access-status"
        className="inline-flex min-h-12 w-full items-center justify-center gap-3 rounded-md bg-primary px-5 py-3 text-center text-sm font-semibold text-primary-foreground transition-colors hover:bg-primary/90 sm:ml-auto sm:w-auto">
        Continue to requirements wizard<ArrowRight className="h-5 w-5 shrink-0" aria-hidden="true" />
      </Link> : <Button type="button" disabled aria-describedby="wizard-access-status" className="min-h-12 w-full gap-3 px-5 py-3 sm:ml-auto sm:w-auto">
        <LockKeyhole className="h-5 w-5 shrink-0" aria-hidden="true" />Continue to requirements wizard
      </Button>}
    </section>
    <footer className="flex flex-wrap justify-between gap-3 border-t pt-5 text-xs tabular-nums text-muted-foreground">
      <span>Version: {health.data?.version ?? 'Not available'}</span>
      <span>Last updated: {health.dataUpdatedAt ? new Date(health.dataUpdatedAt).toLocaleString() : 'Waiting for backend'}</span>
    </footer>
  </div>
}
