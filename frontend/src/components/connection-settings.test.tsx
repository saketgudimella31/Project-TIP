import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { afterEach, expect, it, vi } from 'vitest'
import { ConnectionSettings } from './connection-settings'
import { requirementsApi, type ConnectionStatus } from '../lib/requirements-api'

const disconnected: ConnectionStatus = {
  gateway_configured: true, gateway_connected: false, qtest_configured: true, qtest_connected: false,
  qtest_project_id: null, jira_configured: true, jira_connected: false, jira_auth_method: 'auto',
  require_connection_sessions: true,
}

afterEach(() => vi.restoreAllMocks())

it('shows unknown status after a failed refresh and recovers without resending credentials', async () => {
  const client = dashboard({ ...disconnected, gateway_connected: true, qtest_connected: true, qtest_project_id: 7, jira_connected: true })
  const gatewayForm = screen.getByRole('form', { name: 'AI Gateway connection' })
  await within(gatewayForm).findByText('Verified connection')
  vi.mocked(requirementsApi.connections).mockRejectedValue(new Error('Network Error'))
  await act(async () => { await client.invalidateQueries() })
  await waitFor(() => expect(screen.queryAllByText('Verified connection')).toHaveLength(0))
  expect(screen.queryByText('Authenticated for project 7')).toBeNull()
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
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><ConnectionSettings /></QueryClientProvider>)
  return client
}

it('connects with the backend default without a dashboard model selector and clears credentials', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true)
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
  expect(screen.getByText(/only in the repository wizard, Step 3: Model settings/)).toBeVisible()
  expect(screen.queryByText(/Finact/)).toBeNull()
  fireEvent.change(screen.getByLabelText('App consumer key'), { target: { value: 'private-consumer' } })
  fireEvent.change(screen.getByLabelText('AppConsumerSecret'), { target: { value: 'private-hmac' } })
  fireEvent.submit(form)
  expect(await within(form).findByText('Verified connection')).toBeVisible()
  expect(requirementsApi.connectGateway).toHaveBeenCalledWith('private-consumer', 'private-hmac')
  expect(screen.getByLabelText('App consumer key')).toHaveValue('')
  expect(screen.getByLabelText('AppConsumerSecret')).toHaveValue('')
  expect(JSON.stringify(client.getQueryCache().getAll().map((query) => query.state.data))).not.toContain('private-')
  expect(localStorageWrite).not.toHaveBeenCalled()
  fireEvent.click(within(form).getByRole('button', { name: 'Disconnect AI Gateway' }))
  await waitFor(() => expect(requirementsApi.disconnect).toHaveBeenCalledWith('gateway'))
  await waitFor(() => expect(within(form).queryByText('Verified connection')).toBeNull())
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

it('shows only a URL destination field before connecting and retains it through verification', async () => {
  const connected = { ...disconnected, qtest_connected: true, qtest_project_id: 71, qtest_module_id: null }
  const resolver = vi.spyOn(requirementsApi, 'resolveQtestModule')
  vi.spyOn(requirementsApi, 'connectQtest').mockResolvedValue(connected)
  dashboard()
  const source = screen.getByLabelText('qTest URL')
  const button = screen.getByRole('button', { name: 'Resolve and save module' })
  expect(source).toBeVisible()
  const reminder = 'Resolve and save the module before proceeding with the qTest import.'
  expect(screen.getByText(reminder)).toBeVisible()
  expect(source).toHaveAccessibleDescription(reminder)
  expect(button).toHaveAccessibleDescription(reminder)
  expect(screen.queryByLabelText('Numeric ID type')).not.toBeInTheDocument()
  expect(screen.queryByLabelText('Module ID (optional)')).not.toBeInTheDocument()
  expect(button).toBeDisabled()
  await waitFor(() => expect(source).toBeEnabled())
  const url = 'https://qtest.example/api/v3/projects/71/modules/69'
  fireEvent.change(source, { target: { value: url } })
  fireEvent.click(button)
  fireEvent.keyDown(source, { key: 'Enter' })
  expect(resolver).not.toHaveBeenCalled()
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: '71' } })
  fireEvent.change(screen.getByLabelText('qTest API token'), { target: { value: 'test-token' } })
  fireEvent.submit(screen.getByRole('form', { name: 'qTest connection' }))
  await waitFor(() => expect(button).toBeEnabled())
  expect(source).toHaveValue(url)
  expect(resolver).not.toHaveBeenCalled()
})

it.each([69, null])('resolves and saves the destination %s using the connected session without a token or upload', async (moduleId) => {
  const connected = { ...disconnected, qtest_connected: true, qtest_project_id: 71, qtest_module_id: 12 }
  let finish!: (value: Awaited<ReturnType<typeof requirementsApi.resolveQtestModule>>) => void
  const resolver = vi.spyOn(requirementsApi, 'resolveQtestModule').mockImplementation(() => new Promise((resolve) => { finish = resolve }))
  const upload = vi.spyOn(requirementsApi, 'uploadQtest')
  const connect = vi.spyOn(requirementsApi, 'connectQtest')
  const client = dashboard(connected)
  const source = screen.getByLabelText('qTest URL')
  await waitFor(() => expect(source).toBeEnabled())
  fireEvent.change(source, { target: { value: 'https://qtest.example/p/71/portal/project#tab=requirements&object=5&id=81' } })
  const button = screen.getByRole('button', { name: 'Resolve and save module' })
  fireEvent.click(button)
  fireEvent.click(button)
  expect(resolver).toHaveBeenCalledExactlyOnceWith(71, 'https://qtest.example/p/71/portal/project#tab=requirements&object=5&id=81')
  expect(button).toBeDisabled()
  expect(source).toBeDisabled()
  expect(screen.getByLabelText('qTest project ID')).toBeDisabled()
  expect(screen.queryByLabelText('Module ID (optional)')).not.toBeInTheDocument()
  const updated = { ...connected, qtest_module_id: moduleId }
  await act(async () => finish({ project_id: 71, module_id: moduleId, module_name: 'Destination', source_id: 81, source_type: 'requirement', connection: updated }))
  expect(screen.getByLabelText('qTest project ID')).toHaveValue('71')
  expect(client.getQueryData(['connections'])).toEqual(updated)
  expect(screen.getByText(moduleId === null ? 'Saved destination: Requirements / Project root' : 'Saved destination: module 69')).toBeVisible()
  expect(upload).not.toHaveBeenCalled()
  expect(connect).not.toHaveBeenCalled()
  expect(screen.getByLabelText('qTest API token')).toHaveValue('')
})

it('keeps the saved destination on lookup failure and refuses a different unconnected project', async () => {
  const connected = { ...disconnected, qtest_connected: true, qtest_project_id: 71, qtest_module_id: 12 }
  const resolver = vi.spyOn(requirementsApi, 'resolveQtestModule').mockRejectedValue(new Error('qTest requirement lookup returned HTTP 404.'))
  dashboard(connected)
  const source = screen.getByLabelText('qTest URL')
  await waitFor(() => expect(source).toBeEnabled())
  fireEvent.change(source, { target: { value: '81' } })
  fireEvent.click(screen.getByRole('button', { name: 'Resolve and save module' }))
  expect(resolver).not.toHaveBeenCalled()
  expect(screen.getByRole('alert')).toHaveTextContent('Paste a full qTest URL')
  const url = 'https://qtest.example/api/v3/projects/71/modules/69'
  fireEvent.change(source, { target: { value: url } })
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: '72' } })
  fireEvent.click(screen.getByRole('button', { name: 'Resolve and save module' }))
  expect(resolver).not.toHaveBeenCalled()
  expect(screen.getByRole('alert')).toHaveTextContent('Connect qTest for the selected project')
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: '71' } })
  fireEvent.click(screen.getByRole('button', { name: 'Resolve and save module' }))
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('HTTP 404'))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Resolve and save module' })).toBeEnabled())
  expect(resolver).toHaveBeenCalledExactlyOnceWith(71, url)
  expect(screen.getByText('Saved destination: module 12')).toBeVisible()
})

it('uses configured Bearer Jira authentication and a valid connection query function', async () => {
  vi.spyOn(requirementsApi, 'connectJira').mockResolvedValue({ ...disconnected, jira_connected: true, jira_auth_method: 'bearer' })
  dashboard({ ...disconnected, jira_auth_method: 'bearer' })
  await screen.findByText('Bearer/PAT authentication is configured.', { exact: false })
  expect(screen.queryByLabelText(/Jira email/)).toBeNull()
  fireEvent.change(screen.getByLabelText('Jira API token or personal access token'), { target: { value: 'private-pat' } })
  fireEvent.submit(screen.getByRole('form', { name: 'Jira connection' }))
  await waitFor(() => expect(requirementsApi.connectJira).toHaveBeenCalledWith('', 'private-pat'))
  expect(requirementsApi.connections).toHaveBeenCalled()
  expect(screen.getByLabelText('Jira API token or personal access token')).toHaveValue('')
})

it.each([
  { savedProject: null, savedModule: null, projectId: 71, expectedModule: null },
  { savedProject: 71, savedModule: 69, projectId: 71, expectedModule: 69 },
  { savedProject: 71, savedModule: 69, projectId: 72, expectedModule: null },
])('preserves only the current project destination when connecting: $savedProject -> $projectId', async ({ savedProject, savedModule, projectId, expectedModule }) => {
  vi.spyOn(requirementsApi, 'connectQtest').mockResolvedValue({
    ...disconnected, qtest_connected: true, qtest_project_id: projectId, qtest_module_id: expectedModule,
  })
  dashboard({
    ...disconnected, qtest_connected: savedProject !== null, qtest_project_id: savedProject, qtest_module_id: savedModule,
  })
  const form = screen.getByRole('form', { name: 'qTest connection' })
  await waitFor(() => expect(within(form).getByRole('button', { name: 'Verify and connect' })).toBeEnabled())
  expect(screen.queryByLabelText('Module ID (optional)')).not.toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: String(projectId) } })
  fireEvent.change(screen.getByLabelText('qTest API token'), { target: { value: 'test-token' } })
  fireEvent.submit(form)
  await waitFor(() => expect(requirementsApi.connectQtest).toHaveBeenCalledExactlyOnceWith(projectId, 'test-token', expectedModule))
  expect(await screen.findByText(expectedModule === null
    ? 'Saved destination: Requirements / Project root' : `Saved destination: module ${expectedModule}`)).toBeVisible()
})