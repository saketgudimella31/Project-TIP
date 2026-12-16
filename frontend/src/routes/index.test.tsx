import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createMemoryHistory, createRootRoute, createRoute, createRouter, RouterProvider } from '@tanstack/react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { Dashboard } from './index'
import { RootLayout } from './__root'
import { requirementsApi, type ConnectionStatus } from '../lib/requirements-api'
import { platformApi } from '../lib/platform-api'

const disconnected: ConnectionStatus = {
  gateway_configured: true, gateway_connected: false, qtest_configured: true, qtest_connected: false,
  qtest_project_id: null, jira_configured: true, jira_connected: false, jira_auth_method: 'auto',
  require_connection_sessions: true,
}

afterEach(() => vi.restoreAllMocks())

async function dashboard(status = disconnected, initialPath = '/', pending?: Promise<ConnectionStatus>, cached?: ConnectionStatus) {
  const connectionRequest = vi.spyOn(requirementsApi, 'connections')
  if (pending) connectionRequest.mockReturnValue(pending)
  else connectionRequest.mockResolvedValue(status)
  vi.spyOn(platformApi, 'health').mockResolvedValue({
    status: 'healthy', services: {}, version: 'test', graph_backend: 'sqlite', retrieval_backend: 'local',
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  if (cached) client.setQueryData(['connections'], cached)
  const root = createRootRoute({ component: RootLayout })
  const home = createRoute({ getParentRoute: () => root, path: '/', component: Dashboard })
  const protectedPage = vi.fn(() => <h1>Requirements wizard destination</h1>)
  const wizard = createRoute({ getParentRoute: () => root, path: '/repositories',
    component: protectedPage })
  const tasks = createRoute({ getParentRoute: () => root, path: '/tasks', component: protectedPage })
  const task = createRoute({ getParentRoute: () => root, path: '/tasks/$taskId', component: protectedPage })
  const metrics = createRoute({ getParentRoute: () => root, path: '/metrics', component: protectedPage })
  const requirements = createRoute({ getParentRoute: () => root, path: '/requirements', component: protectedPage })
  const router = createRouter({ routeTree: root.addChildren([home, wizard, tasks, task, metrics, requirements]),
    history: createMemoryHistory({ initialEntries: [initialPath] }) })
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>)
  await screen.findByRole('navigation', { name: 'Main navigation' })
  if (!pending) {
    await waitFor(() => expect(client.getQueryState(['connections'])?.status).toBe('success'))
    if (!status.gateway_connected || initialPath === '/') await screen.findByRole('heading', { name: 'Start an Analysis' })
    await waitFor(() => expect(screen.queryByText('Checking AI Gateway connection...')).toBeNull())
  }
  return { client, router, protectedPage }
}

it.each([false, true])('orders Requirements second and Tasks third when gateway connected is %s', async (connected) => {
  await dashboard({ ...disconnected, gateway_connected: connected })
  const navigation = screen.getByRole('navigation', { name: 'Main navigation' })
  expect(Array.from(navigation.querySelectorAll('a, button')).map((item) => item.textContent?.trim())).toEqual([
    'Start Analysis', 'Requirements', 'Tasks', 'Metrics',
  ])
})

it('shows the product name in the app header', async () => {
  await dashboard()
  expect(screen.getByRole('heading', { level: 1, name: 'Quality Engineering Studio' })).toBeVisible()
})

it.each(['/', '/repositories', '/tasks', '/metrics', '/requirements'])('uses a consistent full-width shell for %s', async (path) => {
  await dashboard({ ...disconnected, gateway_connected: true }, path)
  expect(screen.getByRole('main')).toHaveClass('w-full', 'max-w-none')
  expect(screen.getByRole('navigation', { name: 'Main navigation' }).firstElementChild).toHaveClass('w-full', 'max-w-none')
})

it('locks every other navigation tab before gateway verification', async () => {
  await dashboard()
  const navigation = within(screen.getByRole('navigation', { name: 'Main navigation' }))
  expect(navigation.getByRole('link', { name: 'Start Analysis' })).toHaveAttribute('href', '/')
  for (const name of ['Tasks', 'Requirements', 'Metrics']) {
    expect(navigation.getByRole('button', { name })).toBeDisabled()
    expect(navigation.queryByRole('link', { name })).toBeNull()
  }
})

it.each(['/tasks', '/repositories', '/metrics', '/requirements', '/tasks/job-1'])(
  'redirects unverified direct access to %s without mounting the page', async (path) => {
    const { router, protectedPage } = await dashboard(disconnected, path)
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
    expect(protectedPage).not.toHaveBeenCalled()
  },
)

it('does not trust cached authentication while the fresh session check is pending or fails', async () => {
  let failCheck!: (reason: Error) => void
  const pending = new Promise<ConnectionStatus>((_resolve, reject) => { failCheck = reject })
  const { router, protectedPage } = await dashboard(disconnected, '/tasks', pending, { ...disconnected, gateway_connected: true })
  expect(await screen.findByText('Checking authentication...')).toBeVisible()
  expect(protectedPage).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Tasks' })).toBeDisabled()
  await act(async () => { failCheck(new Error('Connection status unavailable')) })
  await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  expect(protectedPage).not.toHaveBeenCalled()
})

it('unlocks navigation when gateway verification succeeds without requiring qTest or Jira', async () => {
  const { client } = await dashboard()
  vi.mocked(requirementsApi.connections).mockResolvedValue({ ...disconnected, gateway_connected: true })
  await act(async () => client.setQueryData(['connections'], { ...disconnected, gateway_connected: true }))
  for (const name of ['Tasks', 'Requirements', 'Metrics']) {
    expect(await screen.findByRole('link', { name })).toBeVisible()
  }
})

it.each(['disconnect', 'refresh error'])(
  'removes a protected page and returns to the dashboard after %s', async (reason) => {
    const { client, router } = await dashboard({ ...disconnected, gateway_connected: true }, '/tasks')
    expect(await screen.findByRole('heading', { name: 'Requirements wizard destination' })).toBeVisible()
    if (reason === 'disconnect') {
      vi.mocked(requirementsApi.connections).mockResolvedValue(disconnected)
      await act(async () => client.setQueryData(['connections'], disconnected))
    } else {
      vi.mocked(requirementsApi.connections).mockRejectedValue(new Error('Network Error'))
      await act(async () => { await client.invalidateQueries({ queryKey: ['connections'] }) })
    }
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
    expect(screen.queryByRole('heading', { name: 'Requirements wizard destination' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Tasks' })).toBeDisabled()
  },
)

it('omits system health and shortcut cards while keeping connections and the wizard', async () => {
  await dashboard()
  for (const text of ['System Status', 'Overall system health and services', 'SQLite Analysis Storage',
    'Source Retrieval', 'Task Queue', 'healthy', 'View Tasks', 'Manage Repositories', 'View Metrics']) {
    expect(screen.queryByText(text)).toBeNull()
  }
  expect(screen.queryByText(/AI gateway endpoint:/)).toBeNull()
  expect(screen.getByRole('form', { name: 'AI Gateway connection' })).toBeVisible()
  expect(screen.getByRole('button', { name: 'Continue to requirements wizard' })).toBeDisabled()
})

it('uses an open connection section without a decorative dashboard banner', async () => {
  await dashboard()
  const section = screen.getByRole('region', { name: 'Workspace connections' })
  expect(within(section).getByRole('form', { name: 'AI Gateway connection' })).toBeVisible()
  expect(section).not.toHaveClass('border', 'rounded-lg', 'bg-card')
  expect(screen.queryByText('Your requirements studio')).toBeNull()
  expect(screen.queryByText('From source to review-ready requirements')).toBeNull()
})

it.each([false, true])('omits qTest controls from the dashboard when connected is %s', async (connected) => {
  const connect = vi.spyOn(requirementsApi, 'connectQtest')
  const upload = vi.spyOn(requirementsApi, 'uploadQtest')
  const disconnect = vi.spyOn(requirementsApi, 'disconnect')
  const { client } = await dashboard({ ...disconnected, qtest_connected: connected, qtest_project_id: connected ? 7 : null })
  expect(screen.queryByRole('link', { name: 'qTest authentication' })).toBeNull()
  expect(screen.queryByRole('region', { name: 'qTest authentication' })).toBeNull()
  expect(screen.queryByRole('heading', { name: 'Upload destination' })).toBeNull()
  expect(screen.queryByLabelText('qTest project ID')).toBeNull()
  expect(screen.queryByLabelText('qTest API token')).toBeNull()
  expect(screen.queryByLabelText('qTest URL')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Disconnect qTest' })).toBeNull()
  expect(screen.getByRole('form', { name: 'AI Gateway connection' })).toBeVisible()
  expect(client.getQueryData<ConnectionStatus>(['connections'])?.qtest_connected).toBe(connected)
  expect(screen.getByRole('button', { name: 'Continue to requirements wizard' })).toBeDisabled()
  expect(connect).not.toHaveBeenCalled()
  expect(upload).not.toHaveBeenCalled()
  expect(disconnect).not.toHaveBeenCalled()
})

it('opens the wizard only after gateway verification, without requiring optional service connections', async () => {
  vi.spyOn(requirementsApi, 'connectGateway').mockResolvedValue({ ...disconnected, gateway_connected: true })
  const { router } = await dashboard()
  expect(screen.getByRole('button', { name: 'Continue to requirements wizard' })).toBeDisabled()
  expect(screen.queryByRole('link', { name: 'Continue to requirements wizard' })).toBeNull()
  fireEvent.change(screen.getByLabelText('App consumer key'), { target: { value: 'test-key' } })
  fireEvent.change(screen.getByLabelText('AppConsumerSecret'), { target: { value: 'test-secret' } })
  fireEvent.submit(screen.getByRole('form', { name: 'AI Gateway connection' }))
  const dialog = await screen.findByRole('dialog', { name: 'Verify AI Gateway access?' })
  expect(requirementsApi.connectGateway).not.toHaveBeenCalled()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Verify and connect' }))
  const link = await screen.findByRole('link', { name: 'Continue to requirements wizard' })
  expect(screen.getByText('Ready to generate requirements.')).toBeVisible()
  expect(screen.queryByText('Verified connection')).toBeNull()
  expect(link).toHaveAttribute('href', '/repositories')
  fireEvent.click(link)
  await screen.findByRole('heading', { name: 'Requirements wizard destination' })
  expect(router.state.location.pathname).toBe('/repositories')
})

it('locks the dashboard wizard action again when the gateway is disconnected', async () => {
  vi.spyOn(requirementsApi, 'disconnect').mockResolvedValue(disconnected)
  await dashboard({ ...disconnected, gateway_connected: true })
  expect(screen.getByRole('link', { name: 'Continue to requirements wizard' })).toBeVisible()
  fireEvent.click(within(screen.getByRole('form', { name: 'AI Gateway connection' }))
    .getByRole('button', { name: 'Disconnect AI Gateway' }))
  expect(await screen.findByRole('button', { name: 'Continue to requirements wizard' })).toBeDisabled()
  expect(screen.queryByRole('link', { name: 'Continue to requirements wizard' })).toBeNull()
})

it.each([false, true])('keeps the wizard action below the credential fields when connected is %s', async (connected) => {
  await dashboard({ ...disconnected, gateway_connected: connected })
  const action = screen.getByRole(connected ? 'link' : 'button', { name: 'Continue to requirements wizard' })
  const secret = screen.getByLabelText('AppConsumerSecret')
  if (connected) {
    expect(secret).not.toBeVisible()
    expect(screen.getByRole('button', { name: 'Change connection' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Verify and connect' })).toBeNull()
  } else expect(secret).toBeVisible()
  expect(secret.compareDocumentPosition(action) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0)
  expect(within(screen.getByRole('region', { name: 'Requirements wizard access' }))
    .getByRole(connected ? 'link' : 'button', { name: 'Continue to requirements wizard' })).toBe(action)
})

it.each(['/repositories', '/requirements?task=report-1'])('keeps Requirements highlighted throughout %s', async (path) => {
  await dashboard({ ...disconnected, gateway_connected: true }, path)
  const navigation = within(screen.getByRole('navigation', { name: 'Main navigation' }))
  expect(navigation.getByRole('link', { name: 'Requirements' })).toHaveAttribute('aria-current', 'page')
  expect(navigation.getByRole('link', { name: 'Start Analysis' })).not.toHaveAttribute('aria-current')
})

it('does not unlock using stale verification after a failed connection refresh', async () => {
  const { client } = await dashboard({ ...disconnected, gateway_connected: true })
  expect(screen.getByRole('link', { name: 'Continue to requirements wizard' })).toBeVisible()
  vi.mocked(requirementsApi.connections).mockRejectedValue(new Error('Network Error'))
  await act(async () => { await client.invalidateQueries({ queryKey: ['connections'] }) })
  expect(await screen.findByRole('button', { name: 'Continue to requirements wizard' })).toBeDisabled()
  expect(screen.queryByRole('link', { name: 'Continue to requirements wizard' })).toBeNull()
  expect(screen.getByText('Connection status unavailable.')).toBeVisible()
})