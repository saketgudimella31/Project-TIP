import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowRight, LockKeyhole } from 'lucide-react'
import { Card, CardContent } from '../components/ui/card'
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
  return <div className="space-y-6">
    <header>
      <h2 className="text-3xl font-bold">Dashboard</h2>
      <p>Connect your tools, create requirements, and track your workspace.</p>
    </header>
    {health.isError && <p role="alert">{errorMessage(health.error)}</p>}
    <div className="rounded-2xl border bg-accent p-6 text-foreground">
      <p className="text-sm uppercase tracking-wide text-muted-foreground">Your requirements studio</p>
      <h3 className="mt-2 text-2xl font-semibold">From source to review-ready requirements</h3>
      <p className="mt-2 text-muted-foreground">Connect services, add evidence, choose a model, then review and publish.</p>
      {canOpenWizard ? <Link to="/repositories" search={{ task: undefined }}
        aria-describedby="wizard-access-status"
        className="mt-4 inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 font-semibold text-primary-foreground transition-colors hover:bg-primary/90">
        Open requirements wizard<ArrowRight className="h-4 w-4" aria-hidden="true" />
      </Link> : <Button type="button" disabled aria-describedby="wizard-access-status"
        className="mt-4 h-auto gap-2 whitespace-normal">
        <LockKeyhole className="h-4 w-4" aria-hidden="true" />Open requirements wizard
      </Button>}
      <p id="wizard-access-status" className="mt-2 text-sm text-muted-foreground" role="status">
        {connections.isError ? 'Connection status unavailable.' : connections.isPending
          ? 'Checking AI Gateway connection...' : canOpenWizard ? 'AI Gateway verified.' : 'AI Gateway verification required.'}
      </p>
    </div>
    <ConnectionSettings />
    <Card>
      <CardContent className="flex flex-wrap justify-between gap-2 p-6 text-sm">
        <span>Version: {health.data?.version ?? 'Not available'}</span>
        <span>Last updated: {health.dataUpdatedAt ? new Date(health.dataUpdatedAt).toLocaleString() : 'Waiting for backend'}</span>
      </CardContent>
    </Card>
  </div>
}
