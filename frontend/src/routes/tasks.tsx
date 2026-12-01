import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ListTodo, RefreshCw } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Label } from '../components/ui/label'
import { Select } from '../components/ui/select'
import { requirementsApi, errorMessage } from '../lib/requirements-api'
import { platformApi } from '../lib/platform-api'

export const Route = createFileRoute('/tasks')({ component: Tasks })

function Tasks() {
  const queryClient = useQueryClient()
  const [filter, setFilter] = useState('all')
  const tasks = useQuery({
    queryKey: ['all-tasks'],
    queryFn: platformApi.tasks,
    refetchInterval: 2000,
  })
  const cancel = useMutation({
    mutationFn: requirementsApi.cancel,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['all-tasks'] }),
  })
  const allTasks = tasks.data?.tasks ?? []
  const visible = allTasks.filter((task) => filter === 'all' || task.status === filter)
  return <div className="page-frame space-y-6">
    <header className="page-header">
      <div>
        <h2 className="page-title flex items-center gap-3"><ListTodo className="h-7 w-7 text-primary" aria-hidden="true" />Tasks</h2>
        <p className="page-description">Document processing</p>
      </div>
      <Button variant="ghost" disabled={tasks.isFetching} onClick={() => tasks.refetch()}>
        <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />Refresh
      </Button>
    </header>
    {tasks.isError && <p role="alert">{errorMessage(tasks.error)}</p>}
    {cancel.isError && <p role="alert">{errorMessage(cancel.error)}</p>}
    <dl className="summary-strip">
      {[
        { label: 'Total', value: tasks.data?.total_count, color: '' },
        { label: 'Running', status: 'running', color: 'text-blue-600' },
        { label: 'Pending', status: 'pending', color: 'text-amber-600' },
        { label: 'Success', status: 'success', color: 'text-green-600' },
        { label: 'Failed', status: 'failed', color: 'text-red-600' },
      ].map(({ label, value, status, color }) => (
        <div key={label} className="min-w-0">
          <dt className="text-sm text-muted-foreground">{label}</dt>
          <dd className={`metric-value ${color}`}>
            {tasks.data ? value ?? allTasks.filter((task) => task.status === status).length : '—'}
          </dd>
        </div>
      ))}
    </dl>
    {tasks.data && tasks.data.total_count > allTasks.length && (
      <p role="note">Status counts and the recent list cover the latest {allTasks.length} tasks; Total includes all saved tasks.</p>
    )}
    <section className="space-y-4" aria-label="Recent tasks">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <h3 className="text-xl font-semibold">Recent tasks</h3>
        <div className="flex min-w-0 items-center gap-3">
          <Label htmlFor="task-filter">Status</Label>
          <Select id="task-filter" className="w-44" value={filter} onChange={(event) => setFilter(event.target.value)}>
            {['all', 'pending', 'running', 'success', 'failed', 'cancelled'].map((status) => (
              <option key={status} value={status}>{status[0].toUpperCase() + status.slice(1)}</option>
            ))}
          </Select>
        </div>
      </header>
      <div>
        {tasks.isPending && <p className="py-12 text-center">Loading tasks...</p>}
        {tasks.data && visible.length === 0 && <p className="py-12 text-center">No tasks found</p>}
        {visible.map((task) => <article key={task.task_id} className="space-y-3 border-t py-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="break-all font-semibold">{task.task_id}</p>
            <span className="status-label" data-state={task.status}>{task.status}</span>
          </div>
          <p className="break-words text-sm text-muted-foreground">{task.message}</p>
          <progress aria-label={`Progress for ${task.task_id}`} className="h-2 w-full accent-primary" max={100} value={task.progress} />
          {task.error && <p role="alert" className="break-words text-sm text-destructive">{task.error}</p>}
          {task.result?.repo_id && <p className="break-all text-sm">Indexed repository ID: {task.result.repo_id}</p>}
          {task.metadata?.kind === 'analysis' && <Link className="inline-flex py-2 text-sm font-semibold text-primary underline-offset-4 hover:underline" to="/repositories" search={{ task: task.task_id }}>Open analysis</Link>}
          {(task.status === 'pending' || task.status === 'running') &&
            <Button variant="outline" disabled={cancel.isPending} onClick={() => cancel.mutate(task.task_id)}>Cancel</Button>}
        </article>)}
      </div>
    </section>
  </div>
}