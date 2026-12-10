import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ListTodo, RefreshCw, Search } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import { Label } from '../components/ui/label'
import { Select } from '../components/ui/select'
import { ErrorNotice } from '../components/ui/error-notice'
import { requirementsApi, errorMessage, type AnalysisTask } from '../lib/requirements-api'
import { platformApi } from '../lib/platform-api'

export const Route = createFileRoute('/tasks')({ component: Tasks })

const statuses = ['pending', 'running', 'success', 'failed', 'cancelled'] as const
const pageSize = 25
const summaryMetrics: { label: string; status?: AnalysisTask['status']; color: string }[] = [
  { label: 'Total', color: '' },
  { label: 'Running', status: 'running', color: 'text-blue-600' },
  { label: 'Pending', status: 'pending', color: 'text-amber-600' },
  { label: 'Success', status: 'success', color: 'text-green-600' },
  { label: 'Failed', status: 'failed', color: 'text-red-600' },
]

export function Tasks() {
  const queryClient = useQueryClient()
  const [filter, setFilter] = useState<AnalysisTask['status'] | undefined>()
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const tasks = useQuery({
    queryKey: ['all-tasks', filter, search, page],
    queryFn: () => platformApi.tasks({ status: filter, search, offset: page * pageSize, limit: pageSize }),
    refetchInterval: 2000,
  })
  const cancel = useMutation({
    mutationFn: requirementsApi.cancel,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['all-tasks'] }),
  })
  const allTasks = tasks.data?.tasks ?? []
  const counts = tasks.data?.status_counts
  const total = tasks.data?.total_count ?? 0
  return <div className="page-frame space-y-6">
    <header className="page-header">
      <div>
        <h2 className="page-title flex items-center gap-3"><ListTodo className="h-7 w-7 text-primary" aria-hidden="true" />Tasks</h2>
        <p className="page-description">Find your requirement-generation and repository-processing tasks, then open their output.</p>
      </div>
      <Button variant="ghost" disabled={tasks.isFetching} onClick={() => tasks.refetch()}>
        <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />Refresh
      </Button>
    </header>
    {tasks.isError && <ErrorNotice title="Task history could not be refreshed" details={errorMessage(tasks.error)}>
      <p>{tasks.data ? 'The last loaded tasks are shown below. ' : ''}Use Refresh to try again. No tasks have been changed.</p>
    </ErrorNotice>}
    {cancel.isError && <ErrorNotice title="Cancellation could not be confirmed" details={errorMessage(cancel.error)}>
      <p>Refresh the task status before retrying; the analysis may still be running.</p>
    </ErrorNotice>}
    <dl className="summary-strip">
      {summaryMetrics.map(({ label, status, color }) => (
        <div key={label} className="min-w-0">
          <dt className="text-sm text-muted-foreground">{label}</dt>
          <dd className={`metric-value ${color}`}>
            {counts && !tasks.isError ? status ? counts[status] ?? 0
              : Object.values(counts).reduce((sum, count) => sum + count, 0) : '—'}
          </dd>
        </div>
      ))}
    </dl>
    <section className="space-y-4" aria-label="Task history">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <form className="min-w-0 flex-1 space-y-2" onSubmit={(event) => {
          event.preventDefault(); setSearch(searchInput.trim()); setPage(0)
        }}>
          <Label htmlFor="task-search">Search tasks</Label>
          <div className="flex gap-2">
            <Input id="task-search" maxLength={200} value={searchInput}
              placeholder="Task name, application, repository or task ID"
              onChange={(event) => setSearchInput(event.target.value)} />
            <Button type="submit" variant="outline">
              <Search className="mr-2 h-4 w-4" aria-hidden="true" />Search
            </Button>
          </div>
        </form>
        <div className="space-y-2">
          <Label htmlFor="task-filter">Status</Label>
          <Select id="task-filter" className="w-44" value={filter ?? 'all'} onChange={(event) => {
            setFilter(statuses.find((status) => status === event.target.value)); setPage(0)
          }}>
            {['all', ...statuses].map((status) => (
              <option key={status} value={status}>{status[0].toUpperCase() + status.slice(1)}</option>
            ))}
          </Select>
        </div>
      </header>
      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full min-w-[850px] text-left text-sm">
          <caption className="sr-only">Saved tasks and their outputs</caption>
          <thead className="bg-secondary/50">
            <tr>{['Task name', 'Type', 'Created', 'Status / progress', 'Output', 'Actions'].map((label) => (
              <th key={label} scope="col" className="px-4 py-3 font-semibold">{label}</th>
            ))}</tr>
          </thead>
          <tbody className="divide-y">
            {tasks.isPending && <tr><td colSpan={6} className="p-10 text-center" role="status">Loading tasks...</td></tr>}
            {tasks.data && allTasks.length === 0 && <tr><td colSpan={6} className="p-10 text-center">No tasks found</td></tr>}
            {allTasks.map((task) => <tr key={task.task_id} className="align-top">
              <th scope="row" className="max-w-xs break-words px-4 py-4 font-medium">
                <span className="line-clamp-2" title={task.task_name ?? task.metadata?.target_application ?? task.task_id}>
                  {task.task_name ?? task.metadata?.target_application ?? task.task_id}
                </span>
                <details className="mt-2 text-xs font-normal">
                  <summary className="w-fit cursor-pointer text-primary underline underline-offset-2">Task details</summary>
                  <p className="mt-2 break-all text-muted-foreground">Tracking reference: {task.task_id}</p>
                  <p className="mt-1 text-muted-foreground">Use this reference to reopen the task or share it with support.</p>
                  {task.error && <p className="mt-2 whitespace-pre-wrap break-words text-destructive">{task.error}</p>}
                </details>
              </th>
              <td className="px-4 py-4">{task.metadata?.kind === 'analysis' ? 'Requirements'
                : task.metadata?.kind === 'ingest' ? 'Repository indexing' : 'Document processing'}</td>
              <td className="whitespace-nowrap px-4 py-4">
                <time dateTime={task.created_at}>{new Date(task.created_at).toLocaleString()}</time>
              </td>
              <td className="min-w-36 space-y-2 px-4 py-4">
                <span className="status-label" data-state={task.status}>{task.status}</span>
                {(task.status === 'pending' || task.status === 'running') && <>
                  <progress aria-label={`Progress for ${task.task_name ?? task.task_id}`}
                    className="h-2 w-full accent-primary" max={100} value={task.progress} />
                  <p className="text-xs text-muted-foreground">{task.progress}% - {task.message}</p>
                </>}
              </td>
              <td className="max-w-sm space-y-2 break-words px-4 py-4">
                <p>{task.output_summary ?? task.message}</p>
              </td>
              <td className="px-4 py-4">
                <div className="flex flex-col items-start gap-3">
                  {task.metadata?.kind === 'analysis' && <Link className="font-semibold text-primary underline"
                    to="/requirements" search={{ task: task.task_id }}>
                    {task.status === 'failed' ? 'View failure' : task.status === 'running' || task.status === 'pending'
                      ? 'View progress' : task.status === 'cancelled' ? 'View details' : 'Open results'}
                  </Link>}
                  {task.document_available && <a className="font-semibold text-primary underline"
                    href={requirementsApi.documentUrl(task.task_id)} download>Download report</a>}
                  {(task.status === 'pending' || task.status === 'running') && <Button type="button" variant="outline" size="sm"
                    disabled={cancel.isPending} onClick={() => cancel.mutate(task.task_id)}>Cancel</Button>}
                </div>
              </td>
            </tr>)}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {tasks.isError ? 'Task history unavailable.' : tasks.data
            ? `${allTasks.length ? page * pageSize + 1 : 0}-${allTasks.length ? page * pageSize + allTasks.length : 0} of ${total} matching tasks`
            : 'Loading task history...'}
        </p>
        <div className="flex gap-2" role="group" aria-label="Task pages">
          <Button type="button" variant="outline" disabled={page === 0 || tasks.isFetching}
            onClick={() => setPage((current) => current - 1)}>Previous</Button>
          <Button type="button" variant="outline" disabled={tasks.isFetching || (page + 1) * pageSize >= total}
            onClick={() => setPage((current) => current + 1)}>Next</Button>
        </div>
      </div>
    </section>
  </div>
}