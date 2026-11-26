import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AxiosHeaders } from 'axios'
import { afterEach, expect, it, vi } from 'vitest'
import { RequirementList, RequirementsPanel } from './requirements'
import { requirementsApi, type Configuration, type Requirement } from '../lib/requirements-api'

afterEach(() => vi.restoreAllMocks())

function wizard(connected = true, taskId?: string) {
  vi.spyOn(requirementsApi, 'configuration').mockResolvedValue({ data: {
    gateway_configured: true, gateway_auth_configured: connected, persistence_configured: true,
    jira_configured: true, server_directories_enabled: true, max_files: 500, max_upload_bytes: 100000,
  } as Configuration } as Awaited<ReturnType<typeof requirementsApi.configuration>>)
  vi.spyOn(requirementsApi, 'connections').mockResolvedValue({
    gateway_connected: connected, gateway_configured: true, jira_configured: true, jira_connected: false,
    qtest_connected: false, qtest_configured: true, qtest_project_id: null,
    require_connection_sessions: true, jira_auth_method: 'auto',
  })
  vi.spyOn(requirementsApi, 'modelProfiles').mockResolvedValue([
    { id: 'configured-a', input_token_budget: 60000, output_token_reserve: 2000, context_token_limit: 62000,
      supports_temperature: true, temperature_min: 0, temperature_max: 1, supports_top_p: true,
      top_p_min: 0.2, top_p_max: 0.9, reasoning_effort_options: ['low', 'high'], verbosity_options: ['low', 'high'],
      defaults: { max_output_tokens: 2000, request_timeout_seconds: 180, temperature: 0.25, top_p: 0.8, reasoning_effort: 'high', verbosity: 'low' } },
    { id: 'configured-b', input_token_budget: 40000, output_token_reserve: 1000, context_token_limit: 41000,
      supports_temperature: false, temperature_min: 0, temperature_max: 2,
      defaults: { max_output_tokens: 1000, request_timeout_seconds: 180 } },
  ])
  vi.spyOn(requirementsApi, 'tasks').mockResolvedValue({ data: { tasks: [] }, status: 200,
    statusText: 'OK', headers: {}, config: { headers: new AxiosHeaders() } })
  vi.spyOn(requirementsApi, 'submit').mockResolvedValue({ data: { task_id: 'new-task' } } as Awaited<ReturnType<typeof requirementsApi.submit>>)
  const onTaskChange = vi.fn()
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <RequirementsPanel taskId={taskId} onTaskChange={onTaskChange} />
  </QueryClientProvider>)
  return onTaskChange
}

const next = () => fireEvent.click(screen.getByRole('button', { name: 'Continue' }))

it('gives optional analysis guidance its own input area and character count', () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  next()
  const guidance = screen.getByRole('region', { name: 'Analysis guidance' })
  const prompt = within(guidance).getByLabelText('Enter your prompt to guide the analysis process')
  expect(within(screen.getByRole('region', { name: 'Source code inputs' })).queryByRole('textbox', {
    name: 'Enter your prompt to guide the analysis process',
  })).toBeNull()
  expect(prompt).toHaveAttribute('aria-describedby', 'analysis-focus-help analysis-focus-count')
  expect(within(guidance).getByText('0 / 2,000 characters')).toBeVisible()
  fireEvent.change(prompt, { target: { value: 'Focus on validation' } })
  expect(within(guidance).getByText('19 / 2,000 characters')).toBeVisible()
  expect(within(guidance).getByText(/All supplied evidence will still be analyzed/)).toBeVisible()
})

it('shows failed analysis details without duplicate status text or an active progress bar', async () => {
  const error = 'Model output failed validation: documentInformation: Field required. No report was published.'
  vi.spyOn(requirementsApi, 'task').mockResolvedValue({ data: {
    task_id: 'failed-task', status: 'failed', message: 'Failed', progress: 40,
    created_at: '2026-11-25T00:00:00Z', error,
  } } as Awaited<ReturnType<typeof requirementsApi.task>>)
  wizard(true, 'failed-task')
  expect(await screen.findByRole('heading', { name: 'Analysis status' })).toBeVisible()
  expect(screen.getAllByText(/^failed$/i)).toHaveLength(1)
  expect(screen.getByRole('alert')).toHaveTextContent(error)
  expect(screen.queryByRole('progressbar', { name: 'Analysis progress' })).toBeNull()
})

it('keeps downloads and status without displaying generated report content', async () => {
  vi.spyOn(requirementsApi, 'task').mockResolvedValue({ data: {
    task_id: 'completed-task', status: 'success', message: 'Completed', progress: 100,
    created_at: '2026-11-26T00:00:00Z',
    result: { analysis: {
      documentTitle: 'Private generated report title', executiveSummary: 'Private executive summary',
      warnings: ['Private report warning'], evidenceConflicts: ['Private evidence conflict'],
      highLevelRequirements: [{ id: 'HLR-001', requirement: 'Private generated requirement', sourceEvidence: [] }],
      nonFunctionalRequirements: [], validationStatement: 'Private validation statement',
    } },
  } } as Awaited<ReturnType<typeof requirementsApi.task>>)
  const upload = vi.spyOn(requirementsApi, 'uploadQtest')
  wizard(true, 'completed-task')
  expect(await screen.findByRole('link', { name: /Final requirements DOCX/ })).toBeVisible()
  expect(screen.getByRole('link', { name: /qTest requirements XLSX/ })).toBeVisible()
  expect(screen.getByRole('link', { name: /Canonical requirements JSON/ })).toBeVisible()
  expect(screen.getByRole('link', { name: /Download all artifacts/ })).toBeVisible()
  expect(screen.getByRole('heading', { name: 'Analysis status' })).toBeVisible()
  expect(screen.queryByText(/Private/)).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Functional requirements' })).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Non-functional requirements' })).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Warnings and scope limitations' })).not.toBeInTheDocument()
  expect(upload).not.toHaveBeenCalled()
})

async function openModelSettings() {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Private application' } })
  next()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['private'], 'private.txt')] } })
  next()
  await screen.findByRole('option', { name: 'configured-a' })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-a' } })
}

it('shows only basic model controls without an advanced section or another gateway check', async () => {
  const authenticate = vi.spyOn(requirementsApi, 'connectGateway')
  await openModelSettings()
  expect(screen.getAllByLabelText('Model')).toHaveLength(1)
  expect(screen.queryByLabelText('App consumer key')).toBeNull()
  expect(screen.getByLabelText('Temperature')).toBeVisible()
  expect(screen.getByLabelText('Maximum output tokens')).toBeVisible()
  expect(screen.queryByText('Advanced settings')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Check model settings' })).toBeNull()
  expect(screen.queryByText(/Optional live check/)).toBeNull()
  for (const label of ['Request timeout in seconds', 'Top-p', 'Reasoning effort', 'Response verbosity']) {
    expect(screen.queryByLabelText(label)).toBeNull()
  }
  expect(requirementsApi.submit).not.toHaveBeenCalled()
  expect(authenticate).not.toHaveBeenCalled()
})

it('does not display evidence paths or mutate internal provenance', () => {
  const item: Requirement = {
    id: 'FR-1', requirement: 'Accept a payment', acceptanceCriterion: 'Payment is accepted',
    priority: 'High', requirementOrigin: ['CODE'], implementationEvidenceStatus: 'VERIFIED',
    evidenceStatus: 'SUPPORTED', validationNotes: '',
    sourceEvidence: [{ sourceType: 'CODE', sourceName: 'Application.java',
      filePath: 'src/main/java/com/example/common/Application.java', externalId: null,
      worksheet: null, row: null, lineStart: 1, lineEnd: 5, evidenceDescription: 'Accepts payments' }],
  }
  const before = JSON.stringify(item)
  render(<RequirementList title="Functional requirements" items={[item]} />)
  expect(screen.getByText('FR-1: Accept a payment')).toBeTruthy()
  expect(screen.queryByText(/Application.java|Source evidence/)).toBeNull()
  expect(JSON.stringify(item)).toBe(before)
})

it('validates each step, preserves inputs on Back, reviews and submits one model without unsupported temperature', async () => {
  const onTaskChange = wizard()
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('Enter the target application')
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  fireEvent.change(screen.getByLabelText(/Project ID for draft memories/), { target: { value: 'draft-project' } })
  next()
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('Provide source code')
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  fireEvent.change(screen.getByLabelText('Enter your prompt to guide the analysis process'), { target: { value: 'Explain payment flows' } })
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Target application')).toHaveValue('Payments')
  next()
  expect(screen.getByLabelText('Enter your prompt to guide the analysis process')).toHaveValue('Explain payment flows')
  expect(screen.getByRole('list', { name: 'Design documents files' })).toHaveTextContent('design.txt')
  next()
  await screen.findByRole('option', { name: 'configured-a' })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-a' } })
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '1.5' } })
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('configured range')
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
  expect(screen.getByLabelText('Temperature')).toBeDisabled()
  next()
  expect(screen.getByRole('heading', { name: /Step 4 of 4/ })).toHaveFocus()
  expect(screen.getAllByText('Explain payment flows').find((element) => element.tagName === 'DD')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Generate requirements' }))
  await waitFor(() => expect(onTaskChange).toHaveBeenCalledWith('new-task'))
  expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    target_application: 'Payments', memory_project_id: 'draft-project',
    model: 'configured-b', temperature: undefined, focus: 'Explain payment flows',
  }), expect.objectContaining({ design_files: [expect.any(File)] }))
})

it('validates, reviews, and submits basic settings without advanced overrides', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  next()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  next()
  await screen.findByRole('option', { name: 'configured-a' })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-a' } })
  expect(screen.getByLabelText('Maximum output tokens')).toHaveValue(2000)
  expect(screen.getByLabelText('Temperature')).toHaveValue(0.25)
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '2001' } })
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('output cap')
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '1500' } })
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.3' } })
  next()
  expect(screen.getByText('1,500')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Temperature')).toHaveValue(0.3)
  expect(screen.getByLabelText('Maximum output tokens')).toHaveValue(1500)
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Generate requirements' }))
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    model: 'configured-a', temperature: 0.3, max_output_tokens: 1500,
  }), expect.anything()))
  const submitted = vi.mocked(requirementsApi.submit).mock.calls[0][0]
  for (const field of ['request_timeout_seconds', 'top_p', 'reasoning_effort', 'verbosity']) {
    expect(submitted).not.toHaveProperty(field)
  }
})

it.each([
  { temperature: 1.5 },
  { temperature: 0 },
])('preserves explicit manual values through review and submission: %j', async (parameters) => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  next()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  next()
  await screen.findByRole('option', { name: 'configured-b' })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
  fireEvent.click(screen.getByLabelText('Manual temperature override'))
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: String(parameters.temperature) } })
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '950' } })
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Temperature')).toHaveValue(parameters.temperature)
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Generate requirements' }))
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    ...parameters, model: 'configured-b', allow_unverified_parameters: true,
    max_output_tokens: 950,
  }), expect.anything()))
})

it('resets overrides and clears model-specific values when switching models', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  next()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  next()
  await screen.findByRole('option', { name: 'configured-a' })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-a' } })
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '1500' } })
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.4' } })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
  expect(screen.getByLabelText('Temperature')).toBeDisabled()
  expect(screen.getByLabelText('Temperature')).toHaveValue(null)
  expect(screen.getByLabelText('Maximum output tokens')).toHaveValue(1000)
  fireEvent.click(screen.getByRole('button', { name: 'Reset model settings' }))
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Generate requirements' }))
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    model: 'configured-b', temperature: undefined, max_output_tokens: undefined,
  }), expect.anything()))
})

it('unlocks manual temperature and submits its entered value only after opt-in', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  next()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  next()
  await screen.findByRole('option', { name: 'configured-b' })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
  expect(screen.getByLabelText('Temperature')).toBeDisabled()
  fireEvent.click(screen.getByLabelText('Manual temperature override'))
  expect(screen.getByLabelText('Temperature')).toBeEnabled()
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.4' } })
  next()
  expect(screen.getByText('Manual temperature override; gateway support unverified')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Temperature')).toHaveValue(0.4)
  expect(screen.getByLabelText('Manual temperature override')).toBeChecked()
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Generate requirements' }))
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    model: 'configured-b', allow_unverified_parameters: true, temperature: 0.4,
  }), expect.anything()))
})

it('clears unverified values when manual overrides are disabled, reset, or switched to another model', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  next()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  next()
  await screen.findByRole('option', { name: 'configured-b' })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
  for (const action of ['disable', 'reset', 'switch']) {
    fireEvent.click(screen.getByLabelText('Manual temperature override'))
    fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.4' } })
    if (action === 'disable') fireEvent.click(screen.getByLabelText('Manual temperature override'))
    else if (action === 'reset') fireEvent.click(screen.getByRole('button', { name: 'Reset model settings' }))
    else {
      fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-a' } })
      fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
    }
    expect(screen.getByLabelText('Manual temperature override')).not.toBeChecked()
    expect(screen.getByLabelText('Temperature')).toBeDisabled()
    expect(screen.getByLabelText('Temperature')).toHaveValue(null)
  }
})

it('keeps the prompt for files, folders, ZIPs, repositories and local directories; Jira keys require a session', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  next()
  const prompt = screen.getByLabelText('Enter your prompt to guide the analysis process')
  fireEvent.change(prompt, { target: { value: 'Analyze all behavior' } })
  for (const name of ['Folder', 'ZIP archive', 'Files']) {
    fireEvent.click(screen.getByRole('button', { name }))
    expect(prompt).toBeVisible()
  }
  await screen.findByRole('option', { name: 'Allowed server directory' })
  for (const source of ['repository', 'local', 'uploads']) {
    fireEvent.change(screen.getByLabelText('Source'), { target: { value: source } })
    expect(prompt).toHaveValue('Analyze all behavior')
    expect(prompt).toBeVisible()
  }
  fireEvent.change(screen.getByLabelText('Jira story keys (optional)'), { target: { value: 'TIP-123' } })
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('Verify and connect Jira')
  expect(requirementsApi.submit).not.toHaveBeenCalled()
})

it('requires a verified gateway before progressing past model settings', async () => {
  wizard(false)
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  next()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  next()
  await screen.findByRole('option', { name: 'configured-a' })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-a' } })
  next()
  expect(screen.getAllByRole('alert').some((alert) => alert.textContent?.includes('Verify and connect AI Gateway'))).toBe(true)
  expect(requirementsApi.submit).not.toHaveBeenCalled()
})