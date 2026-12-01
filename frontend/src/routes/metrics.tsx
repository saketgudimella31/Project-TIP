import { useQuery } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'
import { Activity, Clock, Database } from 'lucide-react'
import { errorMessage } from '../lib/requirements-api'
import { metricTotal, parseMetrics, platformApi, serviceState } from '../lib/platform-api'

export const Route = createFileRoute('/metrics')({ component: Metrics })

function Metrics() {
  const metrics = useQuery({
    queryKey: ['metrics'],
    queryFn: platformApi.metrics,
    refetchInterval: 10000,
  })
  const health = useQuery({
    queryKey: ['health'], queryFn: platformApi.health, refetchInterval: 10000,
  })
  const samples = parseMetrics(metrics.data ?? '')
  const sqlite = serviceState(health.data, ['sqlite_connected'])
  const total = (names: string[]) => metricTotal(samples, names)?.toLocaleString() ?? 'Not reported'
  const graphQueries = (status: 'success' | 'error') => {
    const values = samples.filter((sample) =>
      sample.name === 'graph_queries_total'
      && new RegExp(`(?:\\{|,)status="${status}"(?:,|\\})`).test(sample.labels))
    return values.length
      ? values.reduce((sum, sample) => sum + sample.value, 0).toLocaleString()
      : 'Not reported'
  }
  return <div className="page-frame space-y-6">
    <header className="page-header"><div>
      <h2 className="page-title flex items-center gap-3"><Activity className="h-7 w-7 text-primary" aria-hidden="true" />Metrics</h2>
      <p className="page-description">System performance</p>
    </div></header>
    {metrics.isError && <p role="alert">{errorMessage(metrics.error)}</p>}
    {health.isError && <p role="alert">{errorMessage(health.error)}</p>}
    <dl className="summary-strip">
      {[
        { label: 'SQLite Status', icon: Database, value: sqlite === undefined ? 'Not reported' : sqlite ? 'Connected' : 'Unavailable',
          description: 'Analysis and source storage', color: sqlite === false ? 'text-red-600' : sqlite ? 'text-green-600' : '' },
        { label: 'Files Ingested', icon: Clock, value: total(['tip_indexed_files', 'files_ingested_total']),
          description: 'Code files currently indexed', color: '' },
        { label: 'Saved Analyses', icon: Database, value: total(['tip_saved_analyses']),
          description: 'Analysis results stored in SQLite', color: '' },
        { label: 'Saved Requirements', icon: Database, value: total(['tip_saved_requirements']),
          description: 'Requirement records stored in SQLite', color: '' },
      ].map(({ label, icon: Icon, value, description, color }) => (
        <div key={label} className="min-w-0">
          <dt className="flex items-center gap-2 text-sm text-muted-foreground"><Icon className="h-4 w-4 shrink-0" aria-hidden="true" />{label}</dt>
          <dd className={`metric-value break-words ${color}`}>{value}</dd>
          <dd className="mt-2 text-xs text-muted-foreground">{description}</dd>
        </div>
      ))}
    </dl>
    <section className="space-y-4 py-2" aria-label="Graph operations">
      <h3 className="text-xl font-semibold">Graph operations</h3>
      <dl className="grid gap-6 sm:grid-cols-3">
        <div>
          <dt className="text-sm text-muted-foreground">Total graph queries</dt>
          <dd className="metric-value">{total(['graph_queries_total'])}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted-foreground">Successful</dt>
          <dd className="metric-value text-emerald-700">{graphQueries('success')}</dd>
        </div>
        <div>
          <dt className="text-sm text-muted-foreground">Failed</dt>
          <dd className="metric-value text-destructive">{graphQueries('error')}</dd>
        </div>
      </dl>
    </section>
    <details className="border-t py-5">
      <summary className="cursor-pointer font-medium">Raw metrics (Prometheus)</summary>
      <pre className="mt-4 min-h-10 overflow-auto text-sm">{metrics.isPending ? 'Loading metrics...' : metrics.data}</pre>
    </details>
  </div>
}