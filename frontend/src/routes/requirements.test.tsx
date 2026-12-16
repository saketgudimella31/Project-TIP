import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AxiosHeaders } from 'axios'
import { afterEach, expect, it, vi } from 'vitest'
import { AnalysisResults, RequirementList, RequirementsPanel } from './requirements'
import { requirementsApi, type AnalysisTask, type Configuration, type ConnectionStatus, type Requirement } from '../lib/requirements-api'

afterEach(() => vi.restoreAllMocks())

it.each([
  { upload: true, git: false, evidence: true },
  { upload: false, git: true, evidence: true },
  { upload: false, git: false, evidence: true },
  { upload: true, git: false, evidence: false },
  { upload: false, git: true, evidence: false },
])('shows the supported source combination %j', async ({ upload, git, evidence }) => {
  wizard()
  await selectModel()
  next()
  expect(screen.getByRole('heading', { name: 'Source' })).toBeVisible()
  expect(within(screen.getByRole('group', { name: 'Select source' })).getAllByRole('checkbox')).toHaveLength(3)
  if (!upload) fireEvent.click(screen.getByRole('checkbox', { name: 'Upload code' }))
  if (git) {
    fireEvent.click(screen.getByRole('checkbox', { name: 'Git' }))
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  }
  if (evidence) {
    fireEvent.click(screen.getByRole('checkbox', { name: 'Supporting evidence' }))
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  }
  fireEvent.click(screen.getByRole('button', { name: 'Configure selected sources' }))
  const dialog = screen.getByRole('dialog', { name: 'Configure sources' })
  expect(dialog).toBeVisible()
  expect(dialog).toHaveClass('max-h-[90dvh]', 'max-w-[96rem]', 'overflow-hidden')
  expect(Boolean(screen.queryByLabelText('Code files'))).toBe(upload)
  expect(Boolean(screen.queryByLabelText(/Repository URL/))).toBe(git)
  expect(Boolean(screen.queryByRole('region', { name: 'Supporting evidence' }))).toBe(evidence)
  const panel = screen.queryByRole('region', { name: 'Source inputs' }) ??
    screen.getByRole('region', { name: 'Supporting evidence' })
  const grid = panel.parentElement
  expect(grid).toHaveClass('grid', 'auto-rows-max', 'items-stretch', 'min-h-0', 'overflow-y-auto')
  const done = within(dialog).getByRole('button', { name: 'Done' })
  expect(done.parentElement).toHaveClass('shrink-0')
  expect(done.parentElement?.parentElement).toBe(dialog)
  if ((upload || git) && evidence) {
    expect(grid).toHaveClass('lg:grid-cols-2')
    expect(screen.getByRole('region', { name: 'Supporting evidence' }).parentElement).toBe(grid)
  } else {
    expect(grid).not.toHaveClass('lg:grid-cols-2')
  }
  fireEvent.click(done)
  expect(screen.queryByRole('dialog', { name: 'Configure sources' })).toBeNull()
})

it('shows invalid Git repository URLs beside the required field', async () => {
  wizard()
  await selectModel()
  next()
  fireEvent.click(screen.getByRole('checkbox', { name: 'Git' }))
  fireEvent.change(screen.getByLabelText(/Repository URL/), { target: { value: 'http://example.com/repo.git' } })
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  next()
  const repositoryUrl = screen.getByLabelText(/Repository URL/)
  expect(repositoryUrl).toHaveAttribute('aria-invalid', 'true')
  expect(repositoryUrl).toHaveAttribute('aria-describedby', 'repo-url-error')
  expect(screen.getByText(/Provide an authorized HTTPS repository URL/, { selector: 'p#repo-url-error' })).toBeVisible()
  fireEvent.change(repositoryUrl, { target: { value: 'https://example.com/repo.git' } })
  expect(screen.queryByText(/Provide an authorized HTTPS repository URL/, { selector: 'p#repo-url-error' })).toBeNull()
})

it('switches code sources without losing selected files', async () => {
  wizard()
  await selectModel()
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Configure selected sources' }))
  fireEvent.change(screen.getByLabelText('Code files'), { target: { files: [new File(['code'], 'source.py')] } })
  closeSupportingEvidence()
  fireEvent.click(screen.getByRole('checkbox', { name: 'Git' }))
  expect(screen.queryByLabelText('Code files')).toBeNull()
  expect(screen.getByLabelText(/Repository URL/)).toBeVisible()
  closeSupportingEvidence()
  expect(screen.getByRole('checkbox', { name: 'Upload code' })).not.toBeChecked()
  fireEvent.click(screen.getByRole('checkbox', { name: 'Upload code' }))
  expect(screen.getByRole('list', { name: 'Code files files' })).toHaveTextContent('source.py')
  closeSupportingEvidence()
  expect(screen.getByRole('checkbox', { name: 'Git' })).not.toBeChecked()
})

it('prevents temperature input with more than one decimal place', async () => {
  wizard()
  await selectModel()
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.26' } })
  expect(screen.getByLabelText('Temperature')).toHaveValue(null)
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.2' } })
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.25' } })
  expect(screen.getByLabelText('Temperature')).toHaveValue(0.2)
  next()
  expect(screen.getByRole('heading', { name: 'Source' })).toBeVisible()
})

it('allows supporting evidence alone and excludes deselected code', async () => {
  const onTaskChange = wizard()
  await selectModel()
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Configure selected sources' }))
  fireEvent.change(screen.getByLabelText('Code files'), { target: { files: [new File(['code'], 'source.py')] } })
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  fireEvent.click(screen.getByRole('checkbox', { name: 'Upload code' }))
  openSupportingEvidence()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['design'], 'design.txt')] } })
  closeSupportingEvidence()
  next()
  generateRequirements()
  await waitFor(() => expect(onTaskChange).toHaveBeenCalledOnce())
  expect(requirementsApi.submit).toHaveBeenCalledWith(
    expect.objectContaining({ code_source: 'uploads' }),
    expect.objectContaining({ code_files: [], design_files: [expect.any(File)] }),
  )
})

it('accepts one decimal while blocking additional typed digits', async () => {
  const user = userEvent.setup()
  wizard()
  await selectModel()
  const input = screen.getByLabelText('Temperature')
  await user.clear(input)
  await user.type(input, '0.288888888')
  expect(input).toHaveValue(0.2)
  next()
  expect(screen.getByRole('heading', { name: 'Source' })).toBeVisible()
})

it('enforces the selected model range, including its boundaries', async () => {
  wizard()
  await selectModel('configured-b')
  fireEvent.click(screen.getByLabelText('Manually edit temperature'))
  const input = screen.getByLabelText('Temperature')
  fireEvent.change(input, { target: { value: '-0.1' } })
  expect(input).toHaveValue(null)
  expect(input).toHaveAccessibleDescription(/between 0 and 2/)
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('between 0 and 2')
  fireEvent.change(input, { target: { value: '0' } })
  expect(input).toHaveValue(0)
  fireEvent.change(input, { target: { value: '2' } })
  expect(input).toHaveValue(2)
  fireEvent.change(input, { target: { value: '2.1' } })
  expect(input).toHaveValue(2)
  expect(input).toHaveAccessibleDescription(/between 0 and 2/)
  fireEvent.change(input, { target: { value: '1.9' } })
  expect(input).toHaveValue(1.9)
  expect(input).not.toHaveAttribute('aria-invalid', 'true')
})

it('allows typing a valid value when the minimum is above zero', async () => {
  const user = userEvent.setup()
  wizard()
  await selectModel('configured-c')
  const input = screen.getByLabelText('Temperature')
  await user.type(input, '0')
  expect(input).toHaveValue(0)
  expect(input).toHaveAccessibleDescription(/between 0.5 and 1.2/)
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('between 0.5 and 1.2')
  await user.type(input, '.5')
  expect(input).toHaveValue(0.5)
  expect(input).not.toHaveAttribute('aria-invalid', 'true')
  next()
  expect(screen.getByRole('heading', { name: 'Source' })).toBeVisible()
})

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
    { id: 'configured-c', input_token_budget: 40000, output_token_reserve: 1000, context_token_limit: 41000,
      supports_temperature: true, temperature_min: 0.5, temperature_max: 1.2,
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

function openSupportingEvidence(type = 'Design Documents') {
  if (!screen.queryByRole('dialog', { name: 'Configure sources' })) {
    const selection = screen.getByRole('checkbox', { name: 'Supporting evidence' })
    if (!selection.hasAttribute('checked') && !(selection as HTMLInputElement).checked) fireEvent.click(selection)
    else fireEvent.click(screen.getByRole('button', { name: 'Configure selected sources' }))
  }
  const evidenceControl = type === 'Design Documents'
    ? screen.queryByLabelText('Design documents')
    : screen.queryByRole('radio', { name: /Fetch from Jira/ })
  if (!evidenceControl) {
    fireEvent.click(screen.getByRole('button', { name: new RegExp(type) }))
  }
}

function closeSupportingEvidence() {
  if (screen.queryByRole('dialog', { name: 'Configure sources' })) {
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  }
}

async function selectModel(model = 'configured-a') {
  await screen.findByRole('option', { name: model })
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: model } })
}

function reviewInputs() {
  next()
  openSupportingEvidence()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  closeSupportingEvidence()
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

it('does not ask for or load applications before qTest upload', () => {
  const lookup = vi.spyOn(requirementsApi, 'qtestApplications')
  wizard(true, undefined, 232)
  expect(lookup).not.toHaveBeenCalled()
  expect(screen.queryByLabelText('Target application')).toBeNull()
})

it('gives optional additional instructions their own input area and character count', async () => {
  wizard()
  await selectModel()
  next()
  const guidance = screen.getByRole('region', { name: 'Additional instructions' })
  expect(screen.getByRole('region', { name: 'Source' })).not.toContainElement(guidance)
  const prompt = within(guidance).getByLabelText('What should TIP focus on?')
  fireEvent.click(screen.getByRole('button', { name: 'Configure selected sources' }))
  expect(within(screen.getByRole('region', { name: 'Source inputs' })).queryByRole('textbox', {
    name: 'What should TIP focus on?',
  })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Done' }))
  expect(prompt).toHaveAttribute('aria-describedby', 'analysis-focus-help analysis-focus-count')
  expect(within(guidance).getByText('0 / 2,000 characters')).toBeVisible()
  fireEvent.change(prompt, { target: { value: 'Focus on validation' } })
  expect(within(guidance).getByText('19 / 2,000 characters')).toBeVisible()
  expect(within(guidance).getByText(/Leave blank to use TIP's standard prompt/)).toBeVisible()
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
  const applications = vi.spyOn(requirementsApi, 'qtestApplications').mockResolvedValue({
    project_id: 7, field_id: 1, applications: [{ label: 'Payments', value: '1' }],
  })
  vi.spyOn(requirementsApi, 'task').mockResolvedValue(taskResponse({
    task_id: 'ready-task', status: 'success', progress: 100, message: 'Completed', created_at: '2026-12-01T00:00:00Z',
    metadata: { application_deferred: true, target_application: 'Not selected (choose during qTest upload)' },
    result: {
      analysis: {
        status: 'SUCCESS', schemaVersion: '2.0', documentTitle: 'Payments', executiveSummary: 'Order status',
        highLevelRequirements: [generatedRequirement], nonFunctionalRequirements: [],
        evidenceConflicts: [], limitations: [], warnings: [], validationStatement: 'Human review required',
      },
      canonical: {
        project: { projectName: 'Not selected (choose during qTest upload)', analysisMode: 'DOCUMENTS', implementationVerified: 'NO' },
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
  expect(applications).not.toHaveBeenCalled()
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
  await screen.findByRole('option', { name: 'Payments' })
  expect(applications).toHaveBeenCalledWith(7, expect.any(AbortSignal))
  fireEvent.change(screen.getByLabelText('Application'), { target: { value: 'Payments' } })
  expect(screen.getByText('Payments', { selector: 'dd' })).toBeVisible()
  await waitFor(() => expect(review).toBeEnabled())
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  expect(screen.queryByLabelText('Destination module')).toBeNull()
  expect(requirementsApi.qtestModules).not.toHaveBeenCalled()
  fireEvent.click(review)
  fireEvent.click(screen.getByRole('button', { name: 'Upload to qTest' }))
  await waitFor(() => expect(upload).toHaveBeenCalledExactlyOnceWith('ready-task', 7, null, undefined, false, false, true, true, 'Payments'))
  expect(await screen.findByText('Requirement uploaded.')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'New analysis' }))
  expect(newAnalysis).toHaveBeenCalledOnce()
  expect(screen.queryByLabelText('Model')).toBeNull()
})

async function openModelSettings() {
  wizard()
  await selectModel()
}

it('shows only basic model controls without an advanced section or another gateway check', async () => {
  const authenticate = vi.spyOn(requirementsApi, 'connectGateway')
  await openModelSettings()
  expect(screen.getByRole('heading', { name: /Step 1 of 4/ })).toBeVisible()
  expect(screen.getByRole('button', { name: 'Step 4: Upload to qTest' })).toBeDisabled()
  const controls = screen.getByRole('region', { name: 'Model and scope controls' })
  expect(within(controls).queryByLabelText('Target application')).toBeNull()
  expect(within(controls).getByLabelText('Model')).toBeVisible()
  expect(within(controls).getByLabelText('Scope')).toBeVisible()
  expect(screen.getAllByRole('heading', { name: /Model and scope/ })).toHaveLength(1)
  expect(screen.queryByLabelText(/Project ID for draft memories/)).toBeNull()
  expect(screen.queryByText('Leave blank to disable saving.')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Back' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Model and scope' })).toBeEnabled()
  expect(screen.getByRole('button', { name: 'Review and generate' })).toBeDisabled()
  expect(screen.queryByRole('heading', { name: 'Draft memories (optional)' })).toBeNull()
  expect(screen.queryByLabelText('Target application')).toBeNull()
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
  await screen.findByRole('option', { name: 'configured-a' })
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('Select an administrator-configured model')
  await selectModel()
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '1.5' } })
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('between 0 and 1')
  fireEvent.change(screen.getByLabelText('Model'), { target: { value: 'configured-b' } })
  expect(screen.getByLabelText('Temperature')).toBeDisabled()
  next()
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('Provide source code')
  openSupportingEvidence()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  closeSupportingEvidence()
  fireEvent.change(screen.getByLabelText('What should TIP focus on?'), { target: { value: 'Explain payment flows' } })
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Model')).toHaveValue('configured-b')
  next()
  expect(screen.getByLabelText('What should TIP focus on?')).toHaveValue('Explain payment flows')
  openSupportingEvidence()
  expect(screen.getByRole('list', { name: 'Design documents files' })).toHaveTextContent('design.txt')
  closeSupportingEvidence()
  next()
  expect(screen.getByRole('heading', { name: /Step 3 of 4/ })).toHaveFocus()
  expect(screen.getAllByText('Explain payment flows').find((element) => element.tagName === 'DD')).toBeVisible()
  generateRequirements()
  await waitFor(() => expect(onTaskChange).toHaveBeenCalledExactlyOnceWith('new-task'))
  expect(requirementsApi.submit).toHaveBeenCalledWith(expect.objectContaining({
    target_application: 'Not selected (choose during qTest upload)', defer_application: true,
    model: 'configured-b', temperature: undefined, focus: 'Explain payment flows',
  }), expect.objectContaining({ design_files: [expect.any(File)] }))
  expect(vi.mocked(requirementsApi.submit).mock.calls[0][0]).not.toHaveProperty('memory_project_id')
})

it('validates, reviews, and submits basic settings without advanced overrides', async () => {
  wizard()
  await selectModel()
  expect(screen.getByLabelText('Maximum output tokens')).toHaveValue(2000)
  expect(screen.getByLabelText('Temperature')).toHaveValue(null)
  expect(screen.getByLabelText('Temperature')).toHaveAttribute('placeholder', 'Default: 0.25')
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '2001' } })
  next()
  expect(screen.getByRole('alert')).toHaveTextContent('output cap')
  fireEvent.change(screen.getByLabelText('Maximum output tokens'), { target: { value: '1500' } })
  fireEvent.change(screen.getByLabelText('Temperature'), { target: { value: '0.3' } })
  expect(screen.getByLabelText('Temperature')).toBeValid()
  reviewInputs()
  expect(screen.getByText('1,500')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  fireEvent.click(screen.getByRole('button', { name: 'Back' }))
  expect(screen.getByLabelText('Temperature')).toHaveValue(0.3)
  expect(screen.getByLabelText('Maximum output tokens')).toHaveValue(1500)
  next()
  next()
  generateRequirements()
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
  await selectModel()
  next()
  const prompt = screen.getByLabelText('What should TIP focus on?')
  fireEvent.change(prompt, { target: { value: 'Analyze all behavior' } })
  fireEvent.click(screen.getByRole('button', { name: 'Configure selected sources' }))
  for (const name of ['Folder', 'ZIP', 'Files']) {
    fireEvent.click(screen.getByRole('button', { name }))
  }
  closeSupportingEvidence()
  for (const source of ['Git', 'Server directory']) {
    fireEvent.click(screen.getByRole('checkbox', { name: source }))
    closeSupportingEvidence()
    fireEvent.click(screen.getByRole('checkbox', { name: source }))
    expect(prompt).toHaveValue('Analyze all behavior')
    expect(prompt).toBeVisible()
  }
  openSupportingEvidence('Jira Stories')
  fireEvent.click(screen.getByRole('radio', { name: /Fetch from Jira/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Connect to Jira Account' }))
  fireEvent.change(screen.getByLabelText('Jira issue keys'), { target: { value: 'TIP-123' } })
  expect(screen.getByRole('button', { name: 'Fetch' })).toBeDisabled()
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }))
  closeSupportingEvidence()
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
  await selectModel()
  next()
  expect(screen.queryByRole('option', { name: 'qTest account' })).toBeNull()
  openSupportingEvidence('Jira Stories')
  fireEvent.click(screen.getByRole('radio', { name: /Fetch from Jira/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Connect to Jira Account' }))
  expect(screen.queryByLabelText('qTest API token')).toBeNull()
  fireEvent.change(screen.getByLabelText('Jira service-account name'), { target: { value: 'svc_tip' } })
  fireEvent.change(screen.getByLabelText('Jira bearer token'),
    { target: { value: 'private-token' } })
  fireEvent.click(screen.getByRole('button', { name: 'Verify and connect' }))
  await waitFor(() => expect(connect).toHaveBeenCalledTimes(1))
  fireEvent.change(screen.getByLabelText('Jira issue keys'), { target: { value: 'TIP-123, TIP-123' } })
  const button = screen.getByRole('button', { name: 'Fetch' })
  await waitFor(() => expect(button).toBeEnabled())
  fireEvent.click(button)
  await waitFor(() => expect(screen.queryByRole('dialog', { name: 'Jira account' })).toBeNull())
  fireEvent.click(screen.getByRole('radio', { name: /Upload Files/ }))
  expect(screen.getByRole('list', { name: 'Jira stories files' })).toHaveTextContent(filename)
  expect(fetch).toHaveBeenCalledExactlyOnceWith(['TIP-123'])
  closeSupportingEvidence()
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
  await selectModel()
  next()
  openSupportingEvidence('Jira Stories')
  expect(screen.getAllByRole('radio')).toHaveLength(2)
  expect(screen.getByRole('radio', { name: /Upload Files/ })).toBeChecked()
  expect(screen.queryByLabelText('Evidence source')).toBeNull()
  expect(screen.getByLabelText('Jira stories')).toHaveAttribute('accept', '.json,.txt,.md')
  const story = new File(['Local story evidence'], 'local-story.md', { type: 'text/markdown' })
  fireEvent.change(screen.getByLabelText('Jira stories'), { target: { files: [story] } })
  fireEvent.click(screen.getByRole('radio', { name: /Fetch from Jira/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Connect to Jira Account' }))
  expect(screen.getByRole('dialog', { name: 'Jira account' })).toBeVisible()
  expect(screen.getByLabelText('Jira bearer token')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }))
  fireEvent.click(screen.getByRole('radio', { name: /Upload Files/ }))
  expect(screen.getByRole('list', { name: 'Jira stories files' })).toHaveTextContent('local-story.md')
  expect(screen.queryByLabelText('Jira bearer token')).toBeNull()
  closeSupportingEvidence()
  next()
  generateRequirements()
  await waitFor(() => expect(requirementsApi.submit).toHaveBeenCalledWith(expect.anything(),
    expect.objectContaining({ story_files: [story] })))
  expect(fetch).not.toHaveBeenCalled()
  expect(connect).not.toHaveBeenCalled()
})

it('requires a verified gateway before leaving application and model', async () => {
  wizard(false)
  await selectModel()
  next()
  expect(screen.getAllByRole('alert').some((alert) => alert.textContent?.includes('Verify and connect AI Gateway'))).toBe(true)
  expect(requirementsApi.submit).not.toHaveBeenCalled()
})

it('keeps inputs editable when generation is cancelled, then locks them after submission', async () => {
  const user = userEvent.setup()
  const browserConfirm = vi.spyOn(window, 'confirm')
  const onTaskChange = wizard()
  await selectModel()
  reviewInputs()
  const generate = screen.getByRole('button', { name: 'Generate requirements' })
  await user.click(generate)
  const dialog = screen.getByRole('dialog', { name: 'Generate requirements?' })
  expect(dialog).toHaveAccessibleDescription(/cannot revisit steps 1-3/)
  expect(within(dialog).getByText(/The inputs for this run will be locked/)).toHaveClass('text-xs')
  expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus()
  expect(requirementsApi.submit).not.toHaveBeenCalled()
  await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
  await waitFor(() => expect(generate).toHaveFocus())
  expect(screen.getByRole('button', { name: 'Back' })).toBeEnabled()
  generateRequirements()
  await waitFor(() => expect(onTaskChange).toHaveBeenCalledOnce())
  expect(browserConfirm).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Back' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Model and scope' })).toBeDisabled()
})

it('opens selected source panels and retains files when reopened', async () => {
  wizard()
  await selectModel()
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Configure selected sources' }))
  expect(screen.getByRole('region', { name: 'Source inputs' })).toBeVisible()
  fireEvent.change(screen.getByLabelText('Code files'), {
    target: { files: [new File(['source'], 'source.py')] },
  })
  closeSupportingEvidence()
  openSupportingEvidence()
  fireEvent.change(screen.getByLabelText('Design documents'), {
    target: { files: [new File(['design'], 'design.pdf')] },
  })
  closeSupportingEvidence()

  openSupportingEvidence()
  expect(screen.getByRole('list', { name: 'Design documents files' })).toHaveTextContent('design.pdf')
  closeSupportingEvidence()
  next()
  expect(screen.getByRole('note')).toHaveTextContent(
    'Inputs lock after submission. Results remain in Tasks; qTest upload is optional.',
  )
})

it('shows one shared upload summary beside the step description without redundant evidence captions', async () => {
  wizard(true, undefined, null, undefined, { max_upload_bytes: 5_000_000_000, max_extracted_bytes: 10_000_000_000 })
  await selectModel()
  next()
  const source = screen.getByRole('region', { name: 'Source' })
  const overview = screen.getByRole('region', { name: /Step 2 of 4/ })
  const limits = within(overview).getByRole('region', { name: 'Upload limits' })
  expect(within(overview).getByText(/Add source code, supporting documents, or both\. Include optional instructions/)).toBeVisible()
  expect(within(source).queryByRole('region', { name: 'Upload limits' })).toBeNull()
  expect(limits.compareDocumentPosition(source) & Node.DOCUMENT_POSITION_FOLLOWING).not.toBe(0)
  expect(limits).toHaveTextContent('Across both sections: maximum 500 uploaded files and 5 GB combined.')
  expect(limits).toHaveTextContent('Processing budget: 10 GB total')
  expect(screen.queryByText('Add designs to explain intended behavior and architecture.')).not.toBeInTheDocument()
  expect(screen.queryByText('Add existing requirements to compare them with the supplied evidence.')).not.toBeInTheDocument()
  openSupportingEvidence()
  fireEvent.change(screen.getByLabelText('Design documents'), { target: { files: [new File(['Design'], 'design.txt')] } })
  closeSupportingEvidence()
  expect(limits).toHaveTextContent('Selected: 1 file')
  for (const value of ['Git', 'Server directory']) {
    fireEvent.click(screen.getByRole('checkbox', { name: value }))
    closeSupportingEvidence()
    fireEvent.click(screen.getByRole('checkbox', { name: value }))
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
  await selectModel()
  next()
  const limitsPanel = screen.getByRole('region', { name: 'Upload limits' })
  expect(limitsPanel).toHaveTextContent(`${limits.max_files ?? 500} uploaded ${limits.max_files === 1 ? 'file' : 'files'}`)
  openSupportingEvidence()
  fireEvent.change(screen.getByLabelText('Design documents'), {
    target: { files: files.map((name) => new File([content], name)) },
  })
  closeSupportingEvidence()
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
  await selectModel()
  next()
  fireEvent.click(screen.getByRole('button', { name: 'Configure selected sources' }))
  fireEvent.change(screen.getByLabelText('Code files'), {
    target: { files: [new File(['x'.repeat(codeBytes)], 'source.py')] },
  })
  closeSupportingEvidence()
  openSupportingEvidence()
  fireEvent.change(screen.getByLabelText('Design documents'), {
    target: { files: [new File(['x'.repeat(evidenceBytes)], 'design.txt')] },
  })
  closeSupportingEvidence()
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