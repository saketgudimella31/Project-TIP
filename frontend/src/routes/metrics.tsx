import { useQuery } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'
import { Activity, RefreshCw } from 'lucide-react'
import { errorMessage } from '../lib/requirements-api'
import { metricTotal, parseMetrics, platformApi, serviceState } from '../lib/platform-api'
import { Button } from '../components/ui/button'
import { ErrorNotice } from '../components/ui/error-notice'

export const Route = createFileRoute('/metrics')({ component: Metrics })

function MetricSummary({ items }: { items: { label: string; value: string; description?: string; color?: string }[] }) {
  return <dl className="summary-strip">
    {items.map(({ label, value, description, color }) => <div key={label} className="min-w-0">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className={`metric-value break-words ${color ?? ''}`}>{value}</dd>
      {description && <dd className="mt-2 text-xs text-muted-foreground">{description}</dd>}
    </div>)}
  </dl>
}

export function Metrics() {
  const metrics = useQuery({
    queryKey: ['metrics'],
    queryFn: platformApi.metrics,
    refetchInterval: 10000,
  })
  const health = useQuery({
    queryKey: ['health'], queryFn: platformApi.health, refetchInterval: 10000,
  })
  const samples = parseMetrics(metrics.isError ? '' : metrics.data ?? '')
  const sqlite = serviceState(health.isError ? undefined : health.data, ['sqlite_connected'])
  const unavailable = metrics.isPending ? 'Loading...' : 'Not reported'
  const display = (value: number | undefined) => value?.toLocaleString() ?? unavailable
  const total = (names: string[]) => display(metricTotal(samples, names))
  const analysisCount = (status: string) => samples.find((sample) =>
    sample.name === 'tip_analysis_tasks' && sample.labels === `{status="${status}"}`)?.value
  const completed = analysisCount('success')
  const failed = analysisCount('failed')
  const successRate = completed === undefined || failed === undefined ? unavailable
    : completed + failed === 0 ? 'No completed runs'
      : `${(100 * completed / (completed + failed)).toLocaleString(undefined, { maximumFractionDigits: 1 })}%`
  const durationCount = metricTotal(samples, ['tip_analysis_duration_seconds_count'])
  const durationTotal = metricTotal(samples, ['tip_analysis_duration_seconds_sum'])
  const averageDuration = durationCount === undefined || durationTotal === undefined ? unavailable
    : durationCount === 0 ? 'Not yet recorded'
      : `${(durationTotal / durationCount).toLocaleString(undefined, { maximumFractionDigits: 1 })} s`
  const graphQueries = (status: 'success' | 'error') => {
    const values = samples.filter((sample) =>
      sample.name === 'graph_queries_total'
      && new RegExp(`(?:\\{|,)status="${status}"(?:,|\\})`).test(sample.labels))
    return values.length
      ? values.reduce((sum, sample) => sum + sample.value, 0).toLocaleString()
      : unavailable
  }
  return <div className="page-frame space-y-6">
    <header className="page-header"><div>
      <h2 className="page-title flex items-center gap-3"><Activity className="h-7 w-7 text-primary" aria-hidden="true" />Metrics</h2>
      <p className="page-description">Requirement-generation performance across saved history. Updates every 10 seconds.</p>
    </div>
      <Button type="button" variant="outline" disabled={metrics.isFetching || health.isFetching}
        onClick={() => { void metrics.refetch(); void health.refetch() }}>
        <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />Refresh metrics
      </Button>
    </header>
    {metrics.isError && <ErrorNotice title="Workflow metrics unavailable" details={errorMessage(metrics.error)}>
      <p>Check the backend connection and use Refresh metrics to try again. Missing values are not shown as zero.</p>
    </ErrorNotice>}
    {metrics.isSuccess && !samples.some((sample) => sample.name === 'tip_analysis_tasks') && (
      <ErrorNotice title="New workflow metrics are not available yet" variant="warning">
        <p>Restart the backend after this update, then select Refresh metrics. Existing system diagnostics remain available below.</p>
      </ErrorNotice>
    )}
    <section aria-label="Requirements generation" className="workflow-panel space-y-4">
      <h3 className="text-xl font-semibold">Requirements generation</h3>
      <p className="text-sm text-muted-foreground">
        Running: {display(analysisCount('running'))}. Queued: {display(analysisCount('pending'))}.
      </p>
      <MetricSummary items={[
        { label: 'Completed analyses', value: display(completed), color: 'text-emerald-700' },
        { label: 'Failed analyses', value: display(failed), color: failed ? 'text-destructive' : undefined },
        { label: 'Success rate', value: successRate, description: 'Completed / (completed + failed). Cancelled runs are excluded.' },
        { label: 'Average generation time', value: averageDuration,
          description: durationCount ? `Based on ${durationCount.toLocaleString()} completed runs with recorded timings.` : 'Only completed runs with recorded timings.' },
      ]} />
    </section>
    <details className="workflow-panel">
      <summary className="cursor-pointer font-semibold">System diagnostics</summary>
      {health.isError && <div className="mt-4"><ErrorNotice title="System status unavailable" details={errorMessage(health.error)}>
        <p>Use Refresh metrics to check the backend status again.</p>
      </ErrorNotice></div>}
      <div className="mt-4 space-y-6">
        <MetricSummary items={[
          { label: 'SQLite status', value: sqlite === undefined ? 'Not reported' : sqlite ? 'Connected' : 'Unavailable' },
          { label: 'Indexed files', value: total(['tip_indexed_files', 'files_ingested_total']) },
          { label: 'Saved analyses', value: total(['tip_saved_analyses']) },
          { label: 'Saved requirements', value: total(['tip_saved_requirements']) },
        ]} />
        <section aria-label="Graph operations" className="space-y-3">
          <h3 className="text-lg font-semibold">Graph operations</h3>
          <MetricSummary items={[
            { label: 'Total graph queries', value: total(['graph_queries_total']) },
            { label: 'Successful', value: graphQueries('success') },
            { label: 'Failed', value: graphQueries('error') },
          ]} />
        </section>
        <details>
          <summary className="cursor-pointer font-medium">Raw metrics (Prometheus)</summary>
          <pre className="mt-4 min-h-10 overflow-auto text-sm">{metrics.isPending ? 'Loading metrics...' : metrics.data}</pre>
        </details>
      </div>
    </details>
    <p className="text-xs text-muted-foreground">Last successful refresh: {metrics.dataUpdatedAt ? new Date(metrics.dataUpdatedAt).toLocaleTimeString() : 'Waiting for metrics'}</p>
  </div>
}