import { beforeEach, expect, it, vi } from 'vitest'
import { requirementsApi } from './requirements-api'

const client = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), delete: vi.fn() }))
vi.mock('axios', () => ({ default: { create: () => client, isAxiosError: () => false } }))

beforeEach(() => {
  vi.resetAllMocks()
  client.get.mockResolvedValue({ data: { models: [] } })
  client.post.mockResolvedValue({ data: { success: true } })
  client.delete.mockResolvedValue({ data: { gateway_connected: false } })
})

it('uses matching typed connection/model routes and session-only qTest upload', async () => {
  await requirementsApi.connections()
  expect(client.get).toHaveBeenCalledWith('/connections')
  expect(await requirementsApi.modelProfiles()).toEqual([])
  expect(client.get).toHaveBeenCalledWith('/models')
  await requirementsApi.connectGateway('consumer', 'secret')
  expect(client.post).toHaveBeenCalledWith('/connections/gateway', { consumer_key: 'consumer', hmac_secret: 'secret' }, { timeout: 0 })
  await requirementsApi.connectQtest(7, 'token')
  expect(client.post).toHaveBeenCalledWith('/connections/qtest', { project_id: 7, token: 'token' }, { timeout: 60_000 })
  await requirementsApi.connectJira('', 'pat')
  expect(client.post).toHaveBeenCalledWith('/connections/jira', { email: '', token: 'pat', auth_method: 'bearer' })
  await requirementsApi.disconnect('gateway')
  expect(client.delete).toHaveBeenCalledWith('/connections/gateway')
  await requirementsApi.uploadQtest('task', 7, null)
  expect(client.post).toHaveBeenCalledWith('/tasks/task/qtest-upload', { project_id: 7, module_id: null, confirmed: true }, { timeout: 0 })
})

it('fetches supporting evidence with identifiers only and the saved service session', async () => {
  const imported = { files: [{ name: 'jira-TIP-123.json', content: 'source evidence' }] }
  client.post.mockResolvedValue({ data: imported })
  expect(await requirementsApi.fetchJiraEvidence(['TIP-123'])).toEqual(imported)
  expect(client.post).toHaveBeenLastCalledWith('/connections/jira/evidence', { issue_keys: ['TIP-123'] }, { timeout: 0 })
  expect(client.post).toHaveBeenCalledOnce()
})

it('keeps Bearer authentication explicit when a Jira service-account name is supplied', async () => {
  await requirementsApi.connectJira('svc_tip', 'pat')
  expect(client.post).toHaveBeenCalledExactlyOnceWith('/connections/jira', {
    email: 'svc_tip', token: 'pat', auth_method: 'bearer',
  })
})

it('fetches application names using the saved session and supports cancellation', async () => {
  const signal = new AbortController().signal
  const catalog = { project_id: 232, field_id: 299, applications: [{ label: 'APM0001453|ERESXPRESS|ACH', value: '71' }] }
  client.get.mockResolvedValue({ data: catalog })
  expect(await requirementsApi.qtestApplications(232, signal)).toEqual(catalog)
  expect(client.get).toHaveBeenCalledExactlyOnceWith('/connections/qtest/applications', {
    params: { project_id: 232 }, timeout: 0, signal,
  })
  expect(client.post).not.toHaveBeenCalled()
})

it('opens the managed browser and submits a confirmed native import without credentials', async () => {
  await requirementsApi.openQtestBrowser(7)
  expect(client.post).toHaveBeenCalledWith('/connections/qtest/browser', { project_id: 7 }, { timeout: 90_000 })
  await requirementsApi.uploadQtestNative('task', 7)
  expect(client.post).toHaveBeenCalledWith('/tasks/task/qtest-native-upload',
    { project_id: 7, confirmed: true, preserve_unmapped: true }, { timeout: 0 })
  expect(client.get).not.toHaveBeenCalled()
})

it('prepares native import and downloads the saved XLSX using read-only requests', async () => {
  await requirementsApi.prepareQtestBrowserImport('task', 232)
  expect(client.get).toHaveBeenCalledWith('/tasks/task/qtest-browser-import', { params: { project_id: 232 } })
  await requirementsApi.downloadQtest('task')
  expect(client.get).toHaveBeenCalledWith('/tasks/task/qtest-xlsx', { responseType: 'blob' })
  expect(client.post).not.toHaveBeenCalled()
})

it('forwards explicitly supplied field mappings without adding credentials', async () => {
  const mapping = { server_url: 'https://qtest.example', project_id: 232, object_type: 'requirements', fields: [] }
  await requirementsApi.uploadQtest('task', 232, undefined, mapping)
  expect(client.post).toHaveBeenCalledWith('/tasks/task/qtest-upload', {
    project_id: 232, module_id: null, confirmed: true, field_mapping: mapping,
  }, { timeout: 0 })
})

it('forwards explicit approval to preserve unmapped metadata', async () => {
  await requirementsApi.uploadQtest('task', 232, 42, undefined, true)
  expect(client.post).toHaveBeenCalledWith('/tasks/task/qtest-upload', {
    project_id: 232, module_id: null, confirmed: true, preserve_unmapped: true,
  }, { timeout: 0 })
})

it('forwards explicit approval for project-default fallback without credentials or fixed field IDs', async () => {
  await requirementsApi.uploadQtest('task', 71, 69, undefined, true, true)
  expect(client.post).toHaveBeenCalledWith('/tasks/task/qtest-upload', {
    project_id: 71, module_id: null, confirmed: true, preserve_unmapped: true, allow_project_defaults: true,
  }, { timeout: 0 })
})

it('approves observed-field mapping without enabling the defaults-only fallback', async () => {
  await requirementsApi.uploadQtest('task', 71, 69, undefined, true, false, true)
  expect(client.post).toHaveBeenCalledWith('/tasks/task/qtest-upload', {
    project_id: 71, module_id: null, confirmed: true, preserve_unmapped: true, allow_observed_fields: true,
  }, { timeout: 0 })
})

it('requests workbook-only Description without enabling metadata preservation', async () => {
  await requirementsApi.uploadQtest('task', 71, 69, undefined, false, false, true, true)
  expect(client.post).toHaveBeenCalledWith('/tasks/task/qtest-upload', {
    project_id: 71, module_id: null, confirmed: true, allow_observed_fields: true, omit_unmapped: true,
  }, { timeout: 0 })
})

it('keeps multipart analysis requests and omits undefined unsupported temperature', async () => {
  const file = new File(['source'], 'input.txt')
  await requirementsApi.submit({ target_application: 'Orders', code_source: 'uploads', upload_kind: 'LOCAL_FILES',
    analysis_mode: 'INCREMENTAL', jira_issue_keys: [], model: 'configured-model', temperature: undefined,
    focus: 'Explain all artifacts',
  }, { code_files: [file], design_files: [], requirements_files: [], story_files: [] })
  const [path, form] = client.post.mock.calls[0]
  expect(path).toBe('/analysis')
  expect(JSON.parse(form.get('options'))).toMatchObject({ model: 'configured-model', focus: 'Explain all artifacts' })
  expect(JSON.parse(form.get('options'))).not.toHaveProperty('temperature')
  expect(form.get('code_files')).toMatchObject({ name: file.name, size: file.size })
})