import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createMemoryHistory, createRootRoute, createRoute, createRouter, RouterProvider } from '@tanstack/react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { Tasks } from './tasks'
import { platformApi, type TaskHistory } from '../lib/platform-api'
import { requirementsApi, type AnalysisTask } from '../lib/requirements-api'

afterEach(() => vi.restoreAllMocks())

const completed: AnalysisTask = {
  task_id: 'analysis-1', task_name: 'Generate requirements - Payments',
  status: 'success', progress: 100, message: 'Completed', created_at: '2026-12-01T10:00:00Z',
  metadata: { kind: 'analysis', target_application: 'Payments' },
  output_summary: '4 requirements generated', document_available: true,
}

async function openTasks() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const root = createRootRoute()
  const tasks = createRoute({ getParentRoute: () => root, path: '/tasks', component: Tasks })
  const results = createRoute({ getParentRoute: () => root, path: '/requirements', component: () => <h1>Saved results</h1> })
  const router = createRouter({
    routeTree: root.addChildren([tasks, results]),
    history: createMemoryHistory({ initialEntries: ['/tasks'] }),
  })
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>)
  await screen.findByRole('table', { name: 'Saved tasks and their outputs' })
}

it('shows readable task names, outputs, errors and only applicable result actions', async () => {
  vi.spyOn(platformApi, 'tasks').mockResolvedValue({
    tasks: [
      completed,
      { ...completed, task_id: 'failed-1', task_name: 'Generate requirements - Orders', status: 'failed',
        output_summary: 'No report published', document_available: false, error: 'Model rejected temperature' },
      { ...completed, task_id: 'index-1', task_name: 'Index repository - orders', metadata: { kind: 'ingest' },
        output_summary: 'Indexed repository: repo-123', document_available: false },
    ],
    total_count: 3, status_counts: { success: 2, failed: 1 },
  })
  await openTasks()
  const success = await screen.findByRole('row', { name: /Generate requirements - Payments/ })
  expect(within(success).getByText('4 requirements generated')).toBeVisible()
  expect(within(success).getByRole('link', { name: 'Open results' })).toHaveAttribute('href', '/requirements?task=analysis-1')
  expect(within(success).getByRole('link', { name: 'Download report' })).toHaveAttribute('href', '/api/v1/tasks/analysis-1/document')
  expect(within(success).queryByRole('progressbar')).toBeNull()
  const failed = screen.getByRole('row', { name: /Generate requirements - Orders/ })
  expect(within(failed).getByText('Model rejected temperature')).not.toBeVisible()
  expect(within(failed).getByRole('link', { name: 'View failure' })).toHaveAttribute('href', '/requirements?task=failed-1')
  fireEvent.click(within(failed).getByText('Task details'))
  expect(within(failed).getByText('Model rejected temperature')).toBeVisible()
  expect(within(failed).getByText('Tracking reference: failed-1')).toBeVisible()
  expect(within(failed).getByText('Use this reference to reopen the task or share it with support.')).toBeVisible()
  expect(within(failed).queryByRole('link', { name: 'Download report' })).toBeNull()
  const indexed = screen.getByRole('row', { name: /Index repository - orders/ })
  expect(within(indexed).getByText('Indexed repository: repo-123')).toBeVisible()
  expect(within(indexed).queryByRole('link', { name: 'Open results' })).toBeNull()
})

it('searches saved history on the server and resets pagination when search or status changes', async () => {
  const query = vi.spyOn(platformApi, 'tasks').mockImplementation(async (params) => {
    const filtered = Boolean(params?.search || params?.status)
    const offset = params?.offset ?? 0
    const count = filtered || offset ? 1 : 25
    return {
      tasks: Array.from({ length: count }, (_, index) => ({
        ...completed, task_id: `task-${offset + index}`, task_name: `Generate requirements - Payments ${offset + index}`,
      })),
      total_count: filtered ? 1 : 26, status_counts: { success: 26, failed: 4 },
    } satisfies TaskHistory
  })
  await openTasks()
  await screen.findByText('1-25 of 26 matching tasks')
  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  await screen.findByText('26-26 of 26 matching tasks')
  expect(query).toHaveBeenLastCalledWith({ status: undefined, search: '', offset: 25, limit: 25 })
  fireEvent.change(screen.getByLabelText('Search tasks'), { target: { value: 'Payments 25' } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))
  await waitFor(() => expect(query).toHaveBeenLastCalledWith({ status: undefined, search: 'Payments 25', offset: 0, limit: 25 }))
  expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
  fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'failed' } })
  await waitFor(() => expect(query).toHaveBeenLastCalledWith({ status: 'failed', search: 'Payments 25', offset: 0, limit: 25 }))
  expect(screen.getByText('30')).toBeVisible()
})

it('keeps cancellation available for running tasks and reports failures explicitly', async () => {
  vi.spyOn(platformApi, 'tasks').mockResolvedValue({
    tasks: [{ ...completed, status: 'running', progress: 40, document_available: false, output_summary: 'Output pending' }],
    total_count: 1, status_counts: { running: 1 },
  })
  const cancel = vi.spyOn(requirementsApi, 'cancel').mockRejectedValue(new Error('Cancellation could not be confirmed'))
  await openTasks()
  expect(await screen.findByRole('progressbar', { name: 'Progress for Generate requirements - Payments' })).toHaveValue(40)
  expect(screen.getByRole('link', { name: 'View progress' })).toHaveAttribute('href', '/requirements?task=analysis-1')
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Cancellation could not be confirmed')
  expect(cancel.mock.calls.map(([taskId]) => taskId)).toEqual(['analysis-1'])
})
