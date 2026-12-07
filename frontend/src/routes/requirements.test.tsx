import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AxiosHeaders } from 'axios'
import { afterEach, expect, it, vi } from 'vitest'
import { AnalysisResults, RequirementList, RequirementsPanel } from './requirements'
import { requirementsApi, type AnalysisTask, type Configuration, type ConnectionStatus, type Requirement } from '../lib/requirements-api'

afterEach(() => vi.restoreAllMocks())

const generatedRequirement: Requirement = {
  id: 'FR-001', requirement: 'Display the order status', acceptanceCriterion: 'The current status is shown',
  priority: null, requirementOrigin: ['JIRA_USER_STORY'], sourceEvidence: [],
  implementationEvidenceStatus: 'IMPLEMENTATION_NOT_EVIDENCED', evidenceStatus: 'PARTIALLY_EVIDENCED',
  validationNotes: '',
}

function taskResponse(data: AnalysisTask): Awaited<ReturnType<typeof requirementsApi.task>> {
  return { data, status: 200, statusText: 'OK', headers: {}, config: { headers: new AxiosHeaders() } }
}

function wizard(connected = true, taskId?: string, qtestProjectId: number | null = null,
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  configurationOverrides: Partial<Configuration> = {}) {
  vi.spyOn(requirementsApi, 'configuration').mockResolvedValue({ data: {
    gateway_configured: true, gateway_auth_configured: connected, persistence_configured: true,
    jira_configured: true, server_directories_enabled: true, max_files: 500, max_upload_bytes: 100000,
    ...configurationOverrides,
  } as Configuration } as Awaited<ReturnType<typeof requirementsApi.configuration>>)
  vi.spyOn(requirementsApi, 'connections').mockResolvedValue({
    gateway_connected: connected, gateway_configured: true, jira_configured: true, jira_connected: false,
    qtest_connected: qtestProjectId !== null, qtest_configured: true, qtest_project_id: qtestProjectId,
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
  vi.spyOn(requirementsApi, 'qtestModules').mockImplementation(async (project_id) => ({ project_id, modules: [] }))
  vi.spyOn(requirementsApi, 'tasks').mockResolvedValue({ data: { tasks: [] }, status: 200,
    statusText: 'OK', headers: {}, config: { headers: new AxiosHeaders() } })
  vi.spyOn(requirementsApi, 'submit').mockResolvedValue({ data: { task_id: 'new-task' } } as Awaited<ReturnType<typeof requirementsApi.submit>>)
  const onTaskChange = vi.fn()
  render(<QueryClientProvider client={queryClient}>
    {taskId ? <AnalysisResults taskId={taskId} onNewAnalysis={onTaskChange} />
      : <RequirementsPanel onTaskChange={onTaskChange} />}
  </QueryClientProvider>)
  return onTaskChange
}

const next = () => fireEvent.click(screen.getByRole('button', { name: 'Continue' }))

async function selectModel(model = 'configured-a') {
  await screen.findByRole('option', { name: model })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: model } })
}

function reviewInputs() {
  next()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  next()
}

function generateRequirements() {
  fireEvent.click(screen.getByRole('button', { name: 'Generate requirements' }))
  const dialog = screen.getByRole('dialog', { name: 'Generate requirements?' })
  expect(requirementsApi.submit).not.toHaveBeenCalled()
  fireEvent.click(within(dialog).getByRole('button', { name: 'Generate requirements' }))
}

it('does not load or display the saved-analysis panel', async () => {
  const clear = vi.spyOn(requirementsApi, 'clearAnalysisHistory')
  wizard()
  await screen.findByRole('option', { name: 'configured-a', hidden: true })
  expect(screen.queryByText(/Previous analyses|No previous analyses|Clear analysis history/i)).toBeNull()
  expect(requirementsApi.tasks).not.toHaveBeenCalled()
  expect(clear).not.toHaveBeenCalled()
})

it('loads and refreshes searchable qTest names even when a duplicate has no unique option ID', async () => {
  const label = 'APM0001453|ERESXPRESS|ACH'
  const lookup = vi.spyOn(requirementsApi, 'qtestApplications').mockResolvedValue({
    project_id: 232, field_id: 299, applications: [
      { label, value: null }, { label: 'APM0001144|FSAMS|DOMESTIC', value: '72' },
    ],
  })
  wizard(true, undefined, 232)
  expect(await screen.findByText('2 active qTest applications')).toBeVisible()
  expect(lookup).toHaveBeenCalledExactlyOnceWith(232, expect.any(AbortSignal))
  const input = screen.getByLabelText('Target application')
  expect(input).toHaveAttribute('list', 'qtest-applications')
  fireEvent.change(input, { target: { value: 'eresx' } })
  const suggestions = document.querySelectorAll('#qtest-applications option')
  expect(Array.from(suggestions).map((option) => option.getAttribute('value'))).toEqual([label])
  fireEvent.change(input, { target: { value: label } })
  expect(input).toHaveValue(label)
  lookup.mockResolvedValue({ project_id: 232, field_id: 299, applications: [{ label, value: '71' }] })
  fireEvent.click(screen.getByRole('button', { name: 'Refresh qTest applications' }))
  expect(await screen.findByText('1 active qTest application')).toBeVisible()
  expect(lookup).toHaveBeenCalledTimes(2)
  expect(input).toHaveValue(label)
})

it('keeps manual entry available when application discovery fails', async () => {
  vi.spyOn(requirementsApi, 'qtestApplications').mockRejectedValue(new Error('qTest application lookup returned HTTP 403.'))
  wizard(true, undefined, 232)
  const input = screen.getByLabelText('Target application')
  fireEvent.change(input, { target: { value: 'Manual application' } })
  expect(await screen.findByRole('alert')).toHaveTextContent('HTTP 403')
  expect(input).toHaveValue('Manual application')
  expect(screen.getByRole('button', { name: 'Refresh qTest applications' })).toBeEnabled()
  expect(document.querySelectorAll('#qtest-applications option')).toHaveLength(0)
})

it.each([232, 233])('discards cached names when reconnecting to project %s', async (projectId) => {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const lookup = vi.spyOn(requirementsApi, 'qtestApplications').mockResolvedValueOnce({
    project_id: 232, field_id: 299, applications: [{ label: 'Old application', value: '1' }],
  })
  wizard(true, undefined, 232, queryClient)
  expect(await screen.findByText('1 active qTest application')).toBeVisible()
  let finish!: (value: Awaited<ReturnType<typeof requirementsApi.qtestApplications>>) => void
  lookup.mockReturnValueOnce(new Promise((resolve) => { finish = resolve }))
  await act(async () => {
    queryClient.setQueryData<ConnectionStatus>(['connections'], (previous) => ({
      ...previous!, qtest_project_id: projectId, qtest_connection_revision: 2,
    }))
  })
  expect(await screen.findByText('Loading qTest applications...')).toBeVisible()
  expect(document.querySelectorAll('#qtest-applications option')).toHaveLength(0)
  await act(async () => finish({
    project_id: projectId, field_id: 300, applications: [{ label: 'New application', value: '2' }],
  }))
  expect(await screen.findByText('1 active qTest application')).toBeVisible()
  expect(document.querySelector('#qtest-applications option')).toHaveAttribute('value', 'New application')
  expect(lookup).toHaveBeenLastCalledWith(projectId, expect.any(AbortSignal))
})

it('hides previously loaded application names when refresh fails', async () => {
  const lookup = vi.spyOn(requirementsApi, 'qtestApplications').mockResolvedValue({
    project_id: 232, field_id: 299, applications: [{ label: 'Old application', value: '1' }],
  })
  wizard(true, undefined, 232)
  expect(await screen.findByText('1 active qTest application')).toBeVisible()
  lookup.mockRejectedValue(new Error('qTest application lookup returned HTTP 403.'))
  fireEvent.click(screen.getByRole('button', { name: 'Refresh qTest applications' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('HTTP 403')
  expect(document.querySelectorAll('#qtest-applications option')).toHaveLength(0)
})

it('does not request application names without a qTest connection', () => {
  const lookup = vi.spyOn(requirementsApi, 'qtestApplications')
  wizard()
  expect(lookup).not.toHaveBeenCalled()
  expect(screen.getByLabelText('Target application')).not.toHaveAttribute('list')
  expect(screen.queryByRole('button', { name: 'Refresh qTest applications' })).toBeNull()
})

it('explains Fiserv application naming for planned qTest uploads', () => {
  wizard()
  const reminder = 'If you plan to upload to qTest, use the official application name that follows Fiserv naming standards.'
  expect(screen.getByText(reminder)).toBeVisible()
  expect(screen.getByLabelText('Target application')).toHaveAccessibleDescription(reminder)
})

it('gives optional analysis guidance its own input area and character count', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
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
  expect(screen.getByRole('alert')).toHaveTextContent('use New analysis to try again')
  expect(screen.getByText(error)).not.toBeVisible()
  fireEvent.click(within(screen.getByRole('alert')).getByText('Technical details'))
  expect(screen.getByText(error)).toBeVisible()
  expect(screen.queryByRole('progressbar', { name: 'Analysis progress' })).toBeNull()
})

it('keeps downloads and status without displaying generated report content', async () => {
  vi.spyOn(requirementsApi, 'task').mockResolvedValue(taskResponse({
    task_id: 'completed-task', status: 'success', message: 'Completed', progress: 100,
    created_at: '2026-11-26T00:00:00Z',
    result: { analysis: {
      status: 'SUCCESS', schemaVersion: '2.0', limitations: [],
      documentTitle: 'Private generated report title', executiveSummary: 'Private executive summary',
      warnings: ['Private report warning'], evidenceConflicts: ['Private evidence conflict'],
      highLevelRequirements: [{ ...generatedRequirement, requirement: 'Private generated requirement' }],
      nonFunctionalRequirements: [], validationStatement: 'Private validation statement',
    } },
  }))
  const upload = vi.spyOn(requirementsApi, 'uploadQtest')
  wizard(true, 'completed-task')
  expect(screen.getByRole('heading', { name: 'Analysis results' })).toBeVisible()
  expect(screen.queryByLabelText('Target application')).toBeNull()
  expect(screen.queryByLabelText('Model')).toBeNull()
  expect(await screen.findByRole('link', { name: 'Download final requirements DOCX' })).toBeVisible()
  expect(screen.getByRole('link', { name: 'Download qTest requirements XLSX' })).toBeVisible()
  expect(screen.getByRole('link', { name: 'Download canonical requirements JSON' })).toBeVisible()
  expect(screen.getByRole('link', { name: /Download all artifacts/ })).toBeVisible()
  expect(screen.getByRole('heading', { name: 'Analysis status' })).toBeVisible()
  expect(screen.queryByText(/Private/)).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Functional requirements' })).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Non-functional requirements' })).not.toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Warnings and scope limitations' })).not.toBeInTheDocument()
  expect(upload).not.toHaveBeenCalled()
  for (const button of within(screen.getByRole('navigation', { name: 'Requirements progress' })).getAllByRole('button').slice(0, 3)) {
    expect(button).toBeDisabled()
  }
  expect(screen.getByRole('button', { name: 'Step 4: Upload to qTest' })).toBeEnabled()
  expect(screen.queryByRole('radio', { name: 'Yes, upload to qTest' })).toBeNull()
})

it('connects qTest and uploads reviewed requirements from the separate results page', async () => {
  vi.spyOn(requirementsApi, 'task').mockResolvedValue(taskResponse({
    task_id: 'ready-task', status: 'success', progress: 100, message: 'Completed', created_at: '2026-12-01T00:00:00Z',
    result: {
      analysis: {
        status: 'SUCCESS', schemaVersion: '2.0', documentTitle: 'Payments', executiveSummary: 'Order status',
        highLevelRequirements: [generatedRequirement], nonFunctionalRequirements: [],
        evidenceConflicts: [], limitations: [], warnings: [], validationStatement: 'Human review required',
      },
      canonical: {
        project: { projectName: 'Payments', analysisMode: 'DOCUMENTS', implementationVerified: 'NO' },
        analysisSummary: { parentRequirements: 1, childRequirements: 0, totalRequirements: 1 },
      },
    },
  }))
  const connected: ConnectionStatus = {
    gateway_connected: true, gateway_configured: true, jira_connected: false, jira_configured: true,
    jira_auth_method: 'auto', qtest_connected: true, qtest_configured: true,
    qtest_project_id: 7, qtest_module_id: null, require_connection_sessions: true,
  }
  vi.spyOn(requirementsApi, 'connectQtest').mockImplementation(async () => {
    vi.mocked(requirementsApi.connections).mockResolvedValue(connected)
    return connected
  })
  const upload = vi.spyOn(requirementsApi, 'uploadQtest').mockResolvedValue({
    success: true, message: 'Requirement uploaded.', created: [{ requirement_id: 'FR-001', qtest_id: '12' }],
    already_uploaded: [], remaining_requirements: 0,
  })
  const newAnalysis = wizard(true, 'ready-task')
  expect(await screen.findByText('1 requirement in the generated report')).toBeVisible()
  expect(screen.queryByLabelText('qTest API token')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Continue to qTest upload' }))
  expect(screen.getByRole('heading', { name: 'Upload to qTest', level: 1 })).toHaveFocus()
  expect(screen.getByRole('button', { name: 'Step 4: Upload to qTest' })).toHaveAttribute('aria-current', 'step')
  expect(screen.queryByRole('radio', { name: 'Yes, upload to qTest' })).toBeNull()
  expect(screen.getAllByRole('heading', { name: 'Upload to qTest' })).toHaveLength(1)
  const review = screen.getByRole('checkbox', { name: 'I have reviewed all requirements in this report.' })
  expect(review).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  fireEvent.change(screen.getByLabelText('qTest project ID'), { target: { value: '7' } })
  fireEvent.change(screen.getByLabelText('qTest API token'), { target: { value: 'private-token' } })
  fireEvent.click(screen.getByRole('button', { name: 'Verify and connect' }))
  await waitFor(() => expect(review).toBeEnabled())
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  expect(screen.queryByLabelText('Destination module')).toBeNull()
  expect(requirementsApi.qtestModules).not.toHaveBeenCalled()
  fireEvent.click(review)
  fireEvent.click(screen.getByRole('button', { name: 'Upload to qTest' }))
  await waitFor(() => expect(upload).toHaveBeenCalledExactlyOnceWith('ready-task', 7, null, undefined, false, false, true, true))
  expect(await screen.findByText('Requirement uploaded.')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'New analysis' }))
  expect(newAnalysis).toHaveBeenCalledOnce()
  expect(screen.queryByLabelText('Model')).toBeNull()
})

async function openModelSettings() {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Private application' } })
  await selectModel()
}

it('shows only basic model controls without an advanced section or another gateway check', async () => {
  const authenticate = vi.spyOn(requirementsApi, 'connectGateway')
  await openModelSettings()
  expect(screen.getByRole('heading', { name: /Step 1 of 4/ })).toBeVisible()
  expect(screen.getByRole('button', { name: 'Step 4: Upload to qTest' })).toBeDisabled()
  expect(screen.getByRole('region', { name: 'Application and analysis scope' })).toBeVisible()
  expect(screen.getByRole('region', { name: 'Model settings' })).toBeVisible()
  expect(screen.queryByLabelText(/Project ID for draft memories/)).toBeNull()
  expect(screen.queryByText('Leave blank to disable saving.')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Back' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Application and model' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Review and generate' })).toBeDisabled()
  expect(screen.queryByRole('heading', { name: 'Draft memories (optional)' })).toBeNull()
  expect(screen.getByLabelText('Target application')).toBeVisible()
  expect(screen.getByLabelText('Model')).toBeVisible()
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
  await selectModel()
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '1.5' } })
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('configured range')
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
  expect(screen.getByLabelText('Temperature')).toBeDisabled()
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
  expect(screen.getByRole('heading', { name: /Step 3 of 4/ })).toHaveFocus()
  expect(screen.getAllByText('Explain payment flows').find((element) => element.tagName === 'DD')).toBeVisible()
  generateRequirements()
  await waitFor(() => expect(onTaskChange).toHaveBeenCalledExactlyOnceWith('new-task'))
  expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    target_application: 'Payments',
    model: 'configured-b', temperature: undefined, focus: 'Explain payment flows',
  }), expect.objectContaining({ design_files: [expect.any(File)] }))
  expect(vi.mocked(requirementsApi.submit).mock.calls[0][0]).not.toHaveProperty('memory_project_id')
})

it('validates, reviews, and submits basic settings without advanced overrides', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  expect(screen.getByLabelText('Maximum output tokens')).toHaveValue(2000)
  expect(screen.getByLabelText('Temperature')).toHaveValue(0.25)
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '2001' } })
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('output cap')
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '1500' } })
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.375' } })
  expect(screen.getByLabelText('Temperature')).toBeValid()
  reviewInputs()
  expect(screen.getByText('1,500')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Temperature')).toHaveValue(0.375)
  expect(screen.getByLabelText('Maximum output tokens')).toHaveValue(1500)
  next()
  next()
  generateRequirements()
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    model: 'configured-a', temperature: 0.375, max_output_tokens: 1500,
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
  await selectModel('configured-b')
  fireEvent.click(screen.getByLabelText('Manually edit temperature'))
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: String(parameters.temperature) } })
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '950' } })
  reviewInputs()
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Temperature')).toHaveValue(parameters.temperature)
  next()
  next()
  generateRequirements()
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    ...parameters, model: 'configured-b', allow_unverified_parameters: true,
    max_output_tokens: 950,
  }), expect.anything()))
})

it('resets overrides and clears model-specific values when switching models', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '1500' } })
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.4' } })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
  expect(screen.getByLabelText('Temperature')).toBeDisabled()
  expect(screen.getByLabelText('Temperature')).toHaveValue(null)
  expect(screen.getByLabelText('Maximum output tokens')).toHaveValue(1000)
  fireEvent.click(screen.getByRole('button', { name: 'Reset model settings' }))
  reviewInputs()
  generateRequirements()
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    model: 'configured-b', temperature: undefined, max_output_tokens: undefined,
  }), expect.anything()))
})

it('unlocks manual temperature and submits its entered value only after opt-in', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel('configured-b')
  expect(screen.getByLabelText('Temperature')).toBeDisabled()
  fireEvent.click(screen.getByLabelText('Manually edit temperature'))
  expect(screen.getByLabelText('Temperature')).toBeEnabled()
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.4' } })
  reviewInputs()
  expect(screen.getByText('Manual temperature override; gateway support unverified')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Temperature')).toHaveValue(0.4)
  expect(screen.getByLabelText('Manually edit temperature')).toBeChecked()
  next()
  next()
  generateRequirements()
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    model: 'configured-b', allow_unverified_parameters: true, temperature: 0.4,
  }), expect.anything()))
})

it('clears unverified values when manual overrides are disabled, reset, or switched to another model', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel('configured-b')
  for (const action of ['disable', 'reset', 'switch']) {
    fireEvent.click(screen.getByLabelText('Manually edit temperature'))
    fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.4' } })
    if (action === 'disable') fireEvent.click(screen.getByLabelText('Manually edit temperature'))
    else if (action === 'reset') fireEvent.click(screen.getByRole('button', { name: 'Reset model settings' }))
    else {
      fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-a' } })
      fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
    }
    expect(screen.getByLabelText('Manually edit temperature')).not.toBeChecked()
    expect(screen.getByLabelText('Temperature')).toBeDisabled()
    expect(screen.getByLabelText('Temperature')).toHaveValue(null)
  }
})

it('keeps the prompt for all sources and requires authentication before fetching Jira evidence', async () => {
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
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
  fireEvent.click(screen.getByRole('radio', { name: 'Jira account' }))
  fireEvent.change(screen.getByLabelText('Jira issue keys'), { target: { value: 'TIP-123' } })
  expect(screen.getByRole('button', { name: 'Fetch stories' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }))
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('Provide source code, supporting evidence, or both')
  expect(requirementsApi.submit).not.toHaveBeenCalled()
})

it('authenticates Jira for evidence and reserves qTest for uploading the result', async () => {
  const connected: ConnectionStatus = {
    gateway_connected: true, gateway_configured: true, jira_connected: true, jira_configured: true,
    jira_auth_method: 'auto', qtest_connected: false, qtest_configured: true,
    qtest_project_id: null, require_connection_sessions: true,
  }
  const connect = vi.spyOn(requirementsApi, 'connectJira').mockImplementation(async () => {
    vi.mocked(requirementsApi.connections).mockResolvedValue(connected)
    return connected
  })
  const filename = 'jira-TIP-123.json'
  const fetch = vi.spyOn(requirementsApi, 'fetchJiraEvidence')
    .mockResolvedValue({ files: [{ name: filename, content: 'Imported source evidence' }] })
  const upload = vi.spyOn(requirementsApi, 'uploadQtest')
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  next()
  expect(screen.queryByRole('option', { name: 'qTest account' })).toBeNull()
  fireEvent.click(screen.getByRole('radio', { name: 'Jira account' }))
  expect(screen.queryByLabelText('qTest API token')).toBeNull()
  fireEvent.change(screen.getByLabelText('Jira API token or personal access token'),
    { target: { value: 'private-token' } })
  fireEvent.click(screen.getByRole('button', { name: 'Verify and connect' }))
  await waitFor(() => expect(connect).toHaveBeenCalledTimes(1))
  fireEvent.change(screen.getByLabelText('Jira issue keys'), { target: { value: 'TIP-123, TIP-123' } })
  const button = screen.getByRole('button', { name: 'Fetch stories' })
  await waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
  await waitFor(() => expect(screen.getByRole('list', { name: 'Jira stories files' })).toHaveTextContent(filename))
  expect(fetch).toHaveBeenCalledExactlyOnceWith(['TIP-123'])
  next()
  expect(screen.getByRole('heading', { name: /Step 3 of 4/ })).toBeVisible()
  generateRequirements()
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({ jira_issue_keys: [] }),
    expect.objectContaining({ story_files: [expect.any(File)] })))
  expect(upload).not.toHaveBeenCalled()
})

it('offers local upload or Jira account under Jira stories without hiding other evidence', async () => {
  const fetch = vi.spyOn(requirementsApi, 'fetchJiraEvidence')
  const connect = vi.spyOn(requirementsApi, 'connectJira')
  wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  next()
  const choices = screen.getByRole('radiogroup', { name: 'Jira story source' })
  expect(within(choices).getAllByRole('radio')).toHaveLength(2)
  expect(within(choices).getByRole('radio', { name: 'Local upload' })).toBeChecked()
  expect(screen.queryByLabelText('Evidence source')).toBeNull()
  expect(screen.getByLabelText('Jira stories')).toHaveAttribute('accept', '.json,.txt,.md')
  const story = new File(['Local story evidence'], 'local-story.md', { type: 'text/markdown' })
  fireEvent.change(screen.getByLabelText('Jira stories'), { target: { files: [story] } })
  fireEvent.click(within(choices).getByRole('radio', { name: 'Jira account' }))
  expect(screen.getByRole('dialog', { name: 'Jira account' })).toBeVisible()
  expect(screen.getByLabelText('Jira API token or personal access token')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }))
  expect(screen.getByRole('button', { name: 'Upload designs' })).toBeVisible()
  expect(screen.getByRole('button', { name: 'Upload requirements' })).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Upload stories' })).toBeNull()
  expect(screen.getByRole('list', { name: 'Jira stories files' })).toHaveTextContent('local-story.md')
  fireEvent.click(within(choices).getByRole('radio', { name: 'Local upload' }))
  expect(screen.getByRole('button', { name: 'Upload stories' })).toBeVisible()
  expect(screen.queryByLabelText('Jira API token or personal access token')).toBeNull()
  next()
  generateRequirements()
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.anything(),
    expect.objectContaining({ story_files: [story] })))
  expect(fetch).not.toHaveBeenCalled()
  expect(connect).not.toHaveBeenCalled()
})

it('requires a verified gateway before leaving application and model', async () => {
  wizard(false)
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  next()
  expect(screen.getAllByRole('alert').some((alert) => alert.textContent?.includes('Verify and connect AI Gateway'))).toBe(true)
  expect(requirementsApi.submit).not.toHaveBeenCalled()
})

it('keeps inputs editable when generation is cancelled, then locks them after submission', async () => {
  const user = userEvent.setup()
  const browserConfirm = vi.spyOn(window, 'confirm')
  const onTaskChange = wizard()
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  reviewInputs()
  const generate = screen.getByRole('button', { name: 'Generate requirements' })
  await user.click(generate)
  const dialog = screen.getByRole('dialog', { name: 'Generate requirements?' })
  expect(dialog).toHaveAccessibleDescription(/cannot revisit steps 1-3/)
  expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus()
  expect(requirementsApi.submit).not.toHaveBeenCalled()
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  await waitFor(() => expect(generate).toHaveFocus())
  expect(screen.getByRole('button', { name: 'Back' })).toBeEnabled()
  generateRequirements()
  await waitFor(() => expect(onTaskChange).toHaveBeenCalledOnce())
  expect(browserConfirm).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Back' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Application and model' })).toBeDisabled()
})

it('shows one shared upload summary beside the step description without redundant evidence captions', async () => {
  wizard(true, undefined, null, undefined, { max_upload_bytes: 5_000_000_000, max_extracted_bytes: 10_000_000_000 })
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  next()
  const source = screen.getByRole('region', { name: 'Source code inputs' })
  const overview = screen.getByRole('region', { name: /Step 2 of 4/ })
  const limits = within(overview).getByRole('region', { name: 'Upload limits' })
  expect(within(overview).getByText('Add source code, supporting documents, or both. Include guidance if you have a specific focus.')).toBeVisible()
  expect(within(source).queryByRole('region', { name: 'Upload limits' })).toBeNull()
  expect(limits.compareDocumentPosition(source) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0)
  expect(limits).toHaveTextContent('Across both sections: maximum 500 uploaded files and 5 GB combined.')
  expect(limits).toHaveTextContent('Processing budget: 10 GB total')
  expect(screen.queryByText('Add designs to explain intended behavior and architecture.')).not.toBeInTheDocument()
  expect(screen.queryByText('Add existing requirements to compare them with the supplied evidence.')).not.toBeInTheDocument()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  expect(limits).toHaveTextContent('Selected: 1 file')
  for (const value of ['repository', 'local', 'uploads']) {
    fireEvent.change(screen.getByLabelText('Source'), { target: { value } })
    expect(within(overview).getByRole('region', { name: 'Upload limits' })).toBeVisible()
    expect(screen.getAllByRole('region', { name: 'Upload limits' })).toHaveLength(1)
  }
})

it.each([
  { limits: { max_files: 1 }, files: ['first.txt', 'second.txt'], content: 'Design', error: 'no more than 1 file' },
  { limits: { max_upload_bytes: 10 }, files: ['design.txt'], content: 'Design content', error: '10 B combined' },
  { limits: { max_supporting_file_bytes: 10 }, files: ['design.txt'], content: 'Design content', error: '10 B supporting-file limit' },
])('shows active upload limits and blocks oversized evidence: $error', async ({ limits, files, content, error }) => {
  wizard(true, undefined, null, undefined, limits)
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  next()
  const limitsPanel = screen.getByRole('region', { name: 'Upload limits' })
  expect(limitsPanel).toHaveTextContent(`${limits.max_files ?? 500} uploaded ${limits.max_files === 1 ? 'file' : 'files'}`)
  fireEvent.change(screen.getByLabelText('Design documents'), {
    target: { files: files.map((name) => new File([content], name)) },
  })
  expect(limitsPanel).toHaveTextContent(`Selected: ${files.length} ${files.length === 1 ? 'file' : 'files'}`)
  next()
  expect(screen.getByRole('alert')).toHaveTextContent(error)
  expect(requirementsApi.submit).not.toHaveBeenCalled()
})

it.each([
  { codeBytes: 8, evidenceBytes: 2, maxFiles: 2, error: '' },
  { codeBytes: 9, evidenceBytes: 2, maxFiles: 2, error: '10 B combined' },
  { codeBytes: 7, evidenceBytes: 3, maxFiles: 2, error: '2 B supporting-file limit' },
  { codeBytes: 8, evidenceBytes: 2, maxFiles: 1, error: 'no more than 1 file' },
])('shares upload allowances across panels without applying the evidence cap to code: %j', async ({ codeBytes, evidenceBytes, maxFiles, error }) => {
  wizard(true, undefined, null, undefined, {
    max_files: maxFiles, max_upload_bytes: 10, max_supporting_file_bytes: 2,
  })
  fireEvent.change(screen.getByLabelText('Target application'), { target: { value: 'Payments' } })
  await selectModel()
  next()
  fireEvent.change(screen.getByLabelText('Code files'), {
    target: { files: [new File(['x'.repeat(codeBytes)], 'source.py')] },
  })
  fireEvent.change(screen.getByLabelText('Design documents'), {
    target: { files: [new File(['x'.repeat(evidenceBytes)], 'design.txt')] },
  })
  next()
  if (error) {
    expect(screen.getByRole('alert')).toHaveTextContent(error)
    expect(requirementsApi.submit).not.toHaveBeenCalled()
  } else {
    expect(screen.getByRole('heading', { name: /Step 3 of 4/ })).toBeVisible()
    generateRequirements()
    await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledOnce())
  }
})

it.each(['pending', 'running', 'failed'] as const)('keeps qTest step 4 locked while analysis is %s', async (status) => {
  vi.spyOn(requirementsApi, 'task').mockResolvedValue(taskResponse({
    task_id: 'not-ready', status, progress: 0, message: status, created_at: '2026-12-03T00:00:00Z',
  }))
  wizard(true, 'not-ready')
  await screen.findByRole('region', { name: 'Analysis status' })
  expect(screen.getByRole('button', { name: 'Step 4: Upload to qTest' })).toBeDisabled()
  expect(screen.queryByRole('button', { name: 'Continue to qTest upload' })).toBeNull()
  expect(screen.queryByRole('region', { name: 'qTest upload step' })).toBeNull()
})