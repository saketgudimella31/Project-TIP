import { fireEvent, render, screen, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { Metrics } from './metrics'
import { platformApi } from '../lib/platform-api'

afterEach(() => vi.restoreAllMocks())

const reported = `
tip_analysis_tasks{status="success"} 3
tip_analysis_tasks{status="failed"} 1
tip_analysis_tasks{status="cancelled"} 2
tip_analysis_tasks{status="running"} 1
tip_analysis_tasks{status="pending"} 0
tip_analysis_duration_seconds_sum 4
tip_analysis_duration_seconds_count 2
tip_indexed_files 20
`

function showMetrics() {
  vi.spyOn(platformApi, 'health').mockResolvedValue({
    status: 'healthy', services: { sqlite_connected: true }, version: 'test',
    graph_backend: 'sqlite', retrieval_backend: 'local',
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><Metrics /></QueryClientProvider>)
}

it('uses actual analysis outcomes and timings without a qTest activity section', async () => {
  vi.spyOn(platformApi, 'metrics').mockResolvedValue(reported)
  showMetrics()
  const generation = within(screen.getByRole('region', { name: 'Requirements generation' }))
  expect(await generation.findByText('75%')).toBeVisible()
  expect(generation.getByText('2 s')).toBeVisible()
  expect(generation.getByText('Based on 2 completed runs with recorded timings.')).toBeVisible()
  expect(screen.queryByRole('region', { name: 'qTest upload activity' })).toBeNull()
  expect(screen.queryByText('Confirmed requirements')).toBeNull()
  expect(screen.getByRole('region', { name: 'Graph operations', hidden: true })).not.toBeVisible()
  fireEvent.click(screen.getByText('System diagnostics'))
  expect(screen.getByRole('region', { name: 'Graph operations' })).toBeVisible()
})

it('does not invent success rates or timing values when there are no completed runs', async () => {
  vi.spyOn(platformApi, 'metrics').mockResolvedValue(`
tip_analysis_tasks{status="success"} 0
tip_analysis_tasks{status="failed"} 0
tip_analysis_duration_seconds_sum 0
tip_analysis_duration_seconds_count 0
`)
  showMetrics()
  expect(await screen.findByText('No completed runs')).toBeVisible()
  expect(screen.getByText('Not yet recorded')).toBeVisible()
  expect(screen.queryByText('0%')).toBeNull()
  expect(screen.queryByText('0 s')).toBeNull()
})

it('keeps missing metrics distinct from reported zero values', async () => {
  vi.spyOn(platformApi, 'metrics').mockResolvedValue('tip_indexed_files 0\n')
  showMetrics()
  const generation = within(screen.getByRole('region', { name: 'Requirements generation' }))
  expect((await generation.findAllByText('Not reported')).length).toBeGreaterThan(0)
  expect(generation.queryByText('0', { exact: true })).toBeNull()
  expect(screen.getByRole('alert')).toHaveTextContent('Restart the backend after this update')
})

it('offers retry guidance without showing technical errors until expanded', async () => {
  vi.spyOn(platformApi, 'metrics').mockRejectedValue(new Error('HTTP 503: internal details'))
  showMetrics()
  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('use Refresh metrics to try again')
  expect(within(alert).getByText('HTTP 503: internal details')).not.toBeVisible()
  fireEvent.click(within(alert).getByText('Technical details'))
  expect(within(alert).getByText('HTTP 503: internal details')).toBeVisible()
})
