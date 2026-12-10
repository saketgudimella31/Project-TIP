import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { ConnectionSettings } from './connection-settings'
import { requirementsApi, type ConnectionStatus } from '../lib/requirements-api'

const disconnected: ConnectionStatus = {
  gateway_configured: true, gateway_connected: false, qtest_configured: true, qtest_connected: false,
  qtest_project_id: null, jira_configured: true, jira_connected: false, jira_auth_method: 'auto',
  jira_base_url: 'https://enterprise-jira.onefiserv.net',
  require_connection_sessions: true,
}

afterEach(() => vi.restoreAllMocks())

it('shows unknown status after a failed refresh and recovers without resending credentials', async () => {
  const client = dashboard({ ...disconnected, gateway_connected: true, qtest_connected: true, qtest_project_id: 7, jira_connected: true })
  const gatewayForm = screen.getByRole('form', { name: 'AI Gateway connection' })
  await within(gatewayForm).findByRole('button', { name: 'Disconnect AI Gateway' })
  expect(within(gatewayForm).queryByText('Verified connection')).toBeNull()
  vi.mocked(requirementsApi.connections).mockRejectedValue(new Error('Network Error'))
  await act(async () => { await client.invalidateQueries() })
  await waitFor(() => expect(screen.queryAllByText('Verified connection')).toHaveLength(0))
  expect(within(screen.getByRole('form', { name: 'qTest connection' })).queryByText('Connected')).toBeNull()
  expect(screen.getAllByText('Connection status unknown; refresh failed.')).toHaveLength(3)
  for (const button of screen.getAllByRole('button', { name: /Verify and connect|Disconnect/ })) {
    expect(button).toBeDisabled()
  }
  const verify = vi.spyOn(requirementsApi, 'connectGateway')
  vi.mocked(requirementsApi.connections).mockResolvedValue(disconnected)
  fireEvent.click(screen.getByRole('button', { name: 'Retry connection status' }))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Retry connection status' })).toBeNull())
  expect(within(gatewayForm).getByRole('button', { name: 'Verify and connect' })).toBeEnabled()
  expect(within(gatewayForm).queryByRole('button', { name: 'Disconnect AI Gateway' })).toBeNull()
  expect(verify).not.toHaveBeenCalled()
})

function dashboard(status = disconnected) {
  vi.spyOn(requirementsApi, 'connections').mockResolvedValue(status)
  vi.spyOn(requirementsApi, 'qtestModules').mockImplementation(async (project_id) => ({
    project_id, modules: [
      { id: 12, name: 'Existing', parent_id: null, path: 'Existing' },
      { id: 69, name: 'Destination', parent_id: 12, path: 'Existing / Destination' },
    ],
  }))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><ConnectionSettings services={['gateway', 'qtest', 'jira']} /></QueryClientProvider>)
  return client
}

function approveGatewayVerification() {
  const dialog = screen.getByRole('dialog', { name: 'Verify AI Gateway access?' })
  expect(dialog).toHaveAccessibleDescription('This sends a small model request and may incur a charge.')
  expect(requirementsApi.connectGateway).not.toHaveBeenCalled()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Verify and connect' }))
}

it('defaults to AI Gateway when no service selection is supplied', async () => {
  vi.spyOn(requirementsApi, 'connections').mockResolvedValue(disconnected)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><ConnectionSettings /></QueryClientProvider>)
  expect(await screen.findByRole('form', { name: 'AI Gateway connection' })).toBeVisible()
  expect(screen.queryByRole('form', { name: 'Jira connection' })).toBeNull()
  expect(screen.queryByRole('form', { name: 'qTest connection' })).toBeNull()
})

it('connects embedded Jira without submitting or nesting the analysis form', async () => {
  const submitAnalysis = vi.fn((event) => event.preventDefault())
  vi.spyOn(requirementsApi, 'connections').mockResolvedValue(disconnected)
  vi.spyOn(requirementsApi, 'connectJira').mockResolvedValue({ ...disconnected, jira_connected: true })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><form aria-label="Analysis" onSubmit={submitAnalysis}>
    <ConnectionSettings services={['jira']} embedded />
  </form></QueryClientProvider>)
  await waitFor(() => expect(screen.getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  expect(screen.getByRole('form', { name: 'Analysis' }).querySelector('form')).toBeNull()
  expect(screen.queryByRole('heading', { name: 'Jira' })).toBeNull()
  expect(screen.queryByText('Optional', { exact: true })).toBeNull()
  fireEvent.change(screen.getByLabelText('Jira service-account name'), { target: { value: 'svc_tip' } })
  fireEvent.change(screen.getByLabelText('Jira bearer token'), { target: { value: 'private-pat' } })
  fireEvent.keyDown(screen.getByLabelText('Jira bearer token'), { key: 'Enter' })
  await waitFor(() => expect(requirementsApi.connectJira).toHaveBeenCalledExactlyOnceWith('svc_tip', 'private-pat', 'bearer'))
  expect(submitAnalysis).not.toHaveBeenCalled()
  expect(screen.getByLabelText('Jira bearer token')).toHaveValue('')
})

it('retains verified Gateway fields masked, outside query data and browser storage, until disconnect', async () => {
  const modelProfiles = vi.spyOn(requirementsApi, 'modelProfiles')
  const localStorageWrite = vi.spyOn(Storage.prototype, 'setItem')
  const connected = { ...disconnected, gateway_connected: true }
  vi.spyOn(requirementsApi, 'connectGateway').mockResolvedValue(connected)
  vi.spyOn(requirementsApi, 'disconnect').mockResolvedValue(disconnected)
  const client = dashboard()
  const form = screen.getByRole('form', { name: 'AI Gateway connection' })
  await waitFor(() => expect(within(form).getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  expect(screen.queryByRole('combobox')).toBeNull()
  expect(screen.queryByLabelText('Model for connection verification')).toBeNull()
  expect(modelProfiles).not.toHaveBeenCalled()
  expect(screen.queryByText(/Step 3: Model settings/)).toBeNull()
  expect(screen.queryByText(/Finact/)).toBeNull()
  fireEvent.change(screen.getByLabelText('App consumer key'), { target: { value: 'private-consumer' } })
  fireEvent.change(screen.getByLabelText('AppConsumerSecret'), { target: { value: 'private-hmac' } })
  fireEvent.submit(form)
  approveGatewayVerification()
  expect(await within(form).findByRole('button', { name: 'Disconnect AI Gateway' })).toBeVisible()
  expect(within(form).queryByText('Verified connection')).toBeNull()
  expect(requirementsApi.connectGateway).toHaveBeenCalledWith('private-consumer', 'private-hmac')
  expect(screen.getByLabelText('App consumer key')).toHaveValue('private-consumer')
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue('private-hmac')
  expect(screen.getByLabelText('App consumer key')).toHaveAttribute('type', 'password')
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveAttribute('type', 'password')
  expect(screen.getByLabelText('AppConsumerSecret')).not.toBeVisible()
  fireEvent.click(within(form).getByRole('button', { name: 'Change connection' }))
  expect(screen.getByLabelText('AppConsumerSecret')).toBeVisible()
  expect(screen.getByLabelText('App consumer key')).toHaveFocus()
  fireEvent.change(screen.getByLabelText('AppConsumerSecret'), { target: { value: 'unverified-change' } })
  fireEvent.click(within(form).getByRole('button', { name: 'Cancel changes' }))
  expect(screen.getByLabelText('AppConsumerSecret')).not.toBeVisible()
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue('private-hmac')
  expect(within(form).getByRole('button', { name: 'Change connection' })).toHaveFocus()
  expect(requirementsApi.connectGateway).toHaveBeenCalledOnce()
  expect(JSON.stringify(client.getQueryCache().getAll().map((query) => query.state.data))).not.toContain('private-')
  expect(localStorageWrite).not.toHaveBeenCalled()
  fireEvent.click(within(form).getByRole('button', { name: 'Disconnect AI Gateway' }))
  await waitFor(() => expect(requirementsApi.disconnect).toHaveBeenCalledWith('gateway'))
  await waitFor(() => expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue(''))
  expect(screen.getByLabelText('App consumer key')).toHaveValue('')
})

it('restores masked verified fields after navigation and clears them when the backend session ends', async () => {
  const connected = { ...disconnected, gateway_connected: true }
  let backendStatus = disconnected
  vi.spyOn(requirementsApi, 'connections').mockImplementation(async () => backendStatus)
  vi.spyOn(requirementsApi, 'connectGateway').mockImplementation(async () => {
    backendStatus = connected
    return connected
  })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = (show: boolean) => <QueryClientProvider client={client}>
    {show ? <ConnectionSettings /> : <p>Requirements wizard</p>}
  </QueryClientProvider>
  const { rerender } = render(view(true))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  fireEvent.change(screen.getByLabelText('App consumer key'), { target: { value: 'session-consumer' } })
  fireEvent.change(screen.getByLabelText('AppConsumerSecret'), { target: { value: 'session-secret' } })
  fireEvent.submit(screen.getByRole('form', { name: 'AI Gateway connection' }))
  approveGatewayVerification()
  await screen.findByRole('button', { name: 'Disconnect AI Gateway' })
  rerender(view(false))
  rerender(view(true))
  await waitFor(() => expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue('session-secret'))
  expect(screen.getByLabelText('App consumer key')).toHaveValue('session-consumer')
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveAttribute('type', 'password')
  backendStatus = disconnected
  await act(async () => { await client.invalidateQueries({ queryKey: ['connections'] }) })
  await waitFor(() => expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue(''))
  expect(screen.getByLabelText('App consumer key')).toHaveValue('')
  rerender(view(false))
  rerender(view(true))
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue('')
})

it('does not retain credentials from a rejected Gateway verification', async () => {
  vi.spyOn(requirementsApi, 'connections').mockResolvedValue(disconnected)
  vi.spyOn(requirementsApi, 'connectGateway').mockRejectedValue(new Error('Gateway verification failed'))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const view = (show: boolean) => <QueryClientProvider client={client}>
    {show ? <ConnectionSettings /> : <p>Other page</p>}
  </QueryClientProvider>
  const { rerender } = render(view(true))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  fireEvent.change(screen.getByLabelText('App consumer key'), { target: { value: 'rejected-consumer' } })
  fireEvent.change(screen.getByLabelText('AppConsumerSecret'), { target: { value: 'rejected-secret' } })
  fireEvent.submit(screen.getByRole('form', { name: 'AI Gateway connection' }))
  approveGatewayVerification()
  expect(await screen.findByRole('alert')).toHaveTextContent('Gateway verification failed')
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue('')
  rerender(view(false))
  rerender(view(true))
  expect(screen.getByLabelText('App consumer key')).toHaveValue('')
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue('')
})

it.each(['Cancel', 'Escape', 'Close dialog'])('dismisses Gateway confirmation with %s without sending credentials', async (dismissal) => {
  const user = userEvent.setup()
  const browserConfirm = vi.spyOn(window, 'confirm')
  const connect = vi.spyOn(requirementsApi, 'connectGateway')
  dashboard()
  const form = screen.getByRole('form', { name: 'AI Gateway connection' })
  const verify = within(form).getByRole('button', { name: 'Verify and connect' })
  await waitFor(() => expect(verify).toBeEnabled())
  fireEvent.change(screen.getByLabelText('App consumer key'), { target: { value: 'pending-key' } })
  fireEvent.change(screen.getByLabelText('AppConsumerSecret'), { target: { value: 'pending-secret' } })
  await user.click(verify)
  const dialog = screen.getByRole('dialog', { name: 'Verify AI Gateway access?' })
  expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus()
  if (dismissal === 'Escape') await user.keyboard('{Escape}')
  else await user.click(within(dialog).getByRole('button', { name: dismissal }))
  await waitFor(() => expect(verify).toHaveFocus())
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(connect).not.toHaveBeenCalled()
  expect(browserConfirm).not.toHaveBeenCalled()
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue('pending-secret')
})

it.each([
  { projectId: 17, moduleId: 83 },
  { projectId: 941, moduleId: null },
])('uses session-provided qTest project and destination values: %j', async ({ projectId, moduleId }) => {
  const connected = { ...disconnected, qtest_connected: true, qtest_project_id: projectId, qtest_module_id: moduleId }
  const client = dashboard(connected)
  const form = screen.getByRole('form', { name: 'qTest connection' })
  expect(await within(form).findByText('Connected')).toBeVisible()
  expect(within(form).getByText(`Project ${projectId}`, { exact: true })).toBeVisible()
  expect(within(form).queryByLabelText('Saved destination')).toBeNull()
  expect(client.getQueryData<ConnectionStatus>(['connections'])?.qtest_module_id).toBe(moduleId)
  expect(screen.getByLabelText('qTest project ID')).toHaveValue(String(projectId))
  expect(screen.getByLabelText('qTest API token')).toBeVisible()
  expect(form.querySelector('details')).toBeNull()
  expect(screen.getByLabelText('qTest project ID')).toBeVisible()
  expect(screen.getByLabelText('qTest API token')).toHaveValue('')
  const refreshed = {
    ...connected, qtest_project_id: projectId + 1, qtest_module_id: null,
  }
  vi.mocked(requirementsApi.connections).mockResolvedValue(refreshed)
  await act(async () => client.setQueryData(['connections'], refreshed))
  expect(await within(form).findByText(`Project ${projectId + 1}`, { exact: true })).toBeVisible()
  expect(screen.getByLabelText('qTest project ID')).toHaveValue(String(projectId + 1))
  expect(client.getQueryData<ConnectionStatus>(['connections'])?.qtest_module_id).toBeNull()
})

it('validates numeric qTest project IDs and displays rejected credentials without marking success', async () => {
  vi.spyOn(requirementsApi, 'connectQtest').mockRejectedValue(new Error('qTest rejected credentials/project access (HTTP 401). No requirements were uploaded.'))
  dashboard()
  const form = screen.getByRole('form', { name: 'qTest connection' })
  await waitFor(() => expect(within(form).getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: 'application-id' } })
  fireEvent.change(screen.getByLabelText('qTest API token'), { target: { value: 'private-token' } })
  fireEvent.submit(form)
  expect(requirementsApi.connectQtest).not.toHaveBeenCalled()
  expect(screen.getByRole('alert')).toHaveTextContent('numeric qTest project ID')
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: '7' } })
  fireEvent.submit(form)
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('HTTP 401'))
  expect(screen.getByLabelText('qTest API token')).toHaveValue('')
  expect(within(form).queryByRole('button', { name: 'Disconnect qTest' })).toBeNull()
})

it('connects qTest without exposing manual destination controls or creating a module', async () => {
  const connected = { ...disconnected, qtest_connected: true, qtest_project_id: 71, qtest_module_id: null }
  const resolver = vi.spyOn(requirementsApi, 'resolveQtestModule')
  const create = vi.spyOn(requirementsApi, 'createQtestModule')
  const upload = vi.spyOn(requirementsApi, 'uploadQtest')
  vi.spyOn(requirementsApi, 'connectQtest').mockResolvedValue(connected)
  dashboard()
  const form = screen.getByRole('form', { name: 'qTest connection' })
  await waitFor(() => expect(within(form).getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  expect(screen.queryByLabelText('qTest URL')).toBeNull()
  expect(screen.queryByLabelText('Destination module')).toBeNull()
  expect(screen.getByLabelText('qTest project ID')).toBeVisible()
  expect(screen.getByLabelText('qTest API token')).toBeVisible()
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: '71' } })
  fireEvent.change(screen.getByLabelText('qTest API token'), { target: { value: 'test-token' } })
  fireEvent.submit(form)
  expect(await within(form).findByText('Connected')).toBeVisible()
  expect(screen.getByLabelText('qTest API token')).toBeVisible()
  expect(screen.getByLabelText('qTest API token')).toHaveValue('')
  expect(screen.getByLabelText('qTest project ID')).toHaveValue('71')
  expect(screen.getByText(/Each new report creates a root-level qTest folder named after its Target application/)).toBeVisible()
  expect(screen.queryByLabelText('Destination module')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Use destination' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Create module' })).toBeNull()
  expect(screen.queryByLabelText('qTest URL')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Resolve and save module' })).toBeNull()
  expect(screen.queryByText('Saving a destination does not upload requirements.')).toBeNull()
  expect(screen.queryByLabelText('Numeric ID type')).not.toBeInTheDocument()
  expect(screen.queryByLabelText('Module ID (optional)')).not.toBeInTheDocument()
  expect(resolver).not.toHaveBeenCalled()
  expect(requirementsApi.qtestModules).not.toHaveBeenCalled()
  expect(create).not.toHaveBeenCalled()
  expect(upload).not.toHaveBeenCalled()
})

it.each([69, null])('leaves legacy module %s unchanged until the reviewed upload', async (moduleId) => {
  const connected = { ...disconnected, qtest_connected: true, qtest_project_id: 71, qtest_module_id: moduleId }
  const select = vi.spyOn(requirementsApi, 'selectQtestDestination')
  const create = vi.spyOn(requirementsApi, 'createQtestModule')
  const upload = vi.spyOn(requirementsApi, 'uploadQtest')
  const connect = vi.spyOn(requirementsApi, 'connectQtest')
  const client = dashboard(connected)
  await within(screen.getByRole('form', { name: 'qTest connection' })).findByText('Connected')
  expect(screen.getByLabelText('qTest project ID')).toHaveValue('71')
  expect(client.getQueryData(['connections'])).toEqual(connected)
  expect(screen.queryByLabelText('Destination module')).toBeNull()
  expect(select).not.toHaveBeenCalled()
  expect(create).not.toHaveBeenCalled()
  expect(upload).not.toHaveBeenCalled()
  expect(connect).not.toHaveBeenCalled()
  expect(screen.getByLabelText('qTest API token')).toHaveValue('')
})

it('blocks report review while an edited project has not been connected', async () => {
  const connected = { ...disconnected, qtest_connected: true, qtest_project_id: 71, qtest_module_id: 12 }
  const pending = vi.fn()
  const connect = vi.spyOn(requirementsApi, 'connectQtest')
  vi.spyOn(requirementsApi, 'connections').mockResolvedValue(connected)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}>
    <ConnectionSettings services={['qtest']} embedded onQtestDestinationPendingChange={pending} />
  </QueryClientProvider>)
  await screen.findByText('Connected')
  expect(pending).toHaveBeenLastCalledWith(false)
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: '72' } })
  await waitFor(() => expect(pending).toHaveBeenLastCalledWith(true))
  expect(client.getQueryData<ConnectionStatus>(['connections'])?.qtest_project_id).toBe(71)
  expect(connect).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: '71' } })
  await waitFor(() => expect(pending).toHaveBeenLastCalledWith(false))
  expect(client.getQueryData<ConnectionStatus>(['connections'])?.qtest_module_id).toBe(12)
})

it('preserves explicitly administrator-configured Basic authentication', async () => {
  const method = 'basic'
  vi.spyOn(requirementsApi, 'connectJira').mockResolvedValue({ ...disconnected, jira_connected: true, jira_auth_method: method })
  dashboard({ ...disconnected, jira_auth_method: method })
  const form = screen.getByRole('form', { name: 'Jira connection' })
  await waitFor(() => expect(within(form).getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  const account = screen.getByLabelText('Jira service-account name')
  expect(account).toHaveAttribute('type', 'text')
  expect(screen.queryByLabelText(/Jira email/)).toBeNull()
  expect(account).toBeRequired()
  fireEvent.change(account, { target: { value: 'svc_tip' } })
  fireEvent.change(screen.getByLabelText('Jira API token'), { target: { value: 'private-token' } })
  expect(form).toBeValid()
  fireEvent.submit(form)
  await waitFor(() => expect(requirementsApi.connectJira).toHaveBeenCalledExactlyOnceWith('svc_tip', 'private-token', 'basic'))
  expect(await within(form).findByText('Verified connection')).toBeVisible()
  expect(screen.getByLabelText('Jira API token')).toHaveValue('')
})

it.each(['auto', 'bearer'] as const)('asks only for service-account name and Bearer token with %s configuration', async (method) => {
  const user = userEvent.setup()
  const connect = vi.spyOn(requirementsApi, 'connectJira').mockResolvedValue({
    ...disconnected, jira_connected: true, jira_auth_method: 'bearer',
  })
  dashboard({ ...disconnected, jira_auth_method: method })
  const form = screen.getByRole('form', { name: 'Jira connection' })
  await within(form).findByText(/https:\/\/enterprise-jira\.onefiserv\.net/)
  const account = within(form).getByLabelText('Jira service-account name')
  const token = within(form).getByLabelText('Jira bearer token')
  const verify = within(form).getByRole('button', { name: 'Verify and connect' })
  expect(form.querySelectorAll('input')).toHaveLength(2)
  expect(within(form).queryByLabelText('Jira server URL')).toBeNull()
  expect(within(form).queryByRole('combobox')).toBeNull()
  expect(account).toBeEnabled()
  expect(token).toBeEnabled()
  expect(token).toHaveAttribute('type', 'password')
  expect(verify).toBeEnabled()
  await user.type(token, 'private-pat')
  await user.click(verify)
  expect(connect).not.toHaveBeenCalled()
  expect(account).toBeInvalid()
  await user.type(account, 'svc_tip')
  await user.click(verify)
  await waitFor(() => expect(connect).toHaveBeenCalledExactlyOnceWith('svc_tip', 'private-pat', 'bearer'))
  expect(await within(form).findByText('Verified connection')).toBeVisible()
  expect(token).toHaveValue('')
})

it('keeps the two credential fields editable when Jira denies access', async () => {
  vi.spyOn(requirementsApi, 'connectJira').mockRejectedValue(new Error('Jira connection check returned HTTP 403.'))
  dashboard()
  const form = screen.getByRole('form', { name: 'Jira connection' })
  await within(form).findByText('Ready to connect')
  const account = screen.getByLabelText('Jira service-account name')
  const token = screen.getByLabelText('Jira bearer token')
  fireEvent.change(account, { target: { value: 'svc_tip' } })
  fireEvent.change(token, { target: { value: 'private-token' } })
  fireEvent.submit(form)
  expect(await screen.findByRole('alert')).toHaveTextContent('HTTP 403')
  expect(within(form).queryByText('Verified connection')).toBeNull()
  expect(account).toBeEnabled()
  expect(account).toHaveValue('svc_tip')
  expect(token).toBeEnabled()
  expect(token).toHaveValue('')
  expect(within(form).getByRole('button', { name: 'Verify and connect' })).toBeEnabled()
})

it.each([
  { savedProject: null, savedModule: null, projectId: 71, expectedModule: null },
  { savedProject: 71, savedModule: 69, projectId: 71, expectedModule: 69 },
  { savedProject: 71, savedModule: 69, projectId: 72, expectedModule: null },
])('preserves only the current project destination when connecting: $savedProject -> $projectId', async ({ savedProject, savedModule, projectId, expectedModule }) => {
  vi.spyOn(requirementsApi, 'connectQtest').mockResolvedValue({
    ...disconnected, qtest_connected: true, qtest_project_id: projectId, qtest_module_id: expectedModule,
  })
  const client = dashboard({
    ...disconnected, qtest_connected: savedProject !== null, qtest_project_id: savedProject, qtest_module_id: savedModule,
  })
  const form = screen.getByRole('form', { name: 'qTest connection' })
  await waitFor(() => expect(within(form).getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  expect(screen.queryByLabelText('Module ID (optional)')).not.toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: String(projectId) } })
  fireEvent.change(screen.getByLabelText('qTest API token'), { target: { value: 'test-token' } })
  fireEvent.submit(form)
  await waitFor(() => expect(requirementsApi.connectQtest).toHaveBeenCalledExactlyOnceWith(projectId, 'test-token', expectedModule))
  await waitFor(() => expect(client.getQueryData<ConnectionStatus>(['connections'])?.qtest_module_id).toBe(expectedModule))
})