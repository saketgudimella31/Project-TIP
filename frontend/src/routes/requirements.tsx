import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Check, Code2, FileArchive, FileText, Files, FolderOpen, Plus, RotateCcw } from 'lucide-react'
import { FileUpload } from '../components/file-upload'
import { SupportingEvidence } from '../components/supporting-evidence'
import { ConnectionSettings } from '../components/connection-settings'
import { DocumentDownload } from '../components/document-download'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import { Label } from '../components/ui/label'
import { Select } from '../components/ui/select'
import {
  requirementsApi, errorMessage, type AnalysisOptions,
  type Requirement, type Uploads,
} from '../lib/requirements-api'

export const Route = createFileRoute('/requirements')({
  validateSearch: (search: Record<string, unknown>): { task?: string; download?: boolean } => ({
    task: typeof search.task === 'string' ? search.task : undefined,
    download: search.download === true || search.download === 'true' ? true : undefined,
  }),
  component: RequirementsResultPage,
})

type WizardOptions = Omit<AnalysisOptions, 'request_timeout_seconds' | 'top_p' | 'reasoning_effort' | 'verbosity'>

const initialOptions: WizardOptions = {
  target_application: '',
  analysis_mode: 'INCREMENTAL',
  code_source: 'uploads',
  upload_kind: 'LOCAL_FILES',
  jira_issue_keys: [],
}

const wizardSteps = ['Application and scope', 'Source and supporting evidence', 'Review and generate']
const stepDescriptions = [
  'Application, analysis scope, and model.',
  'Add source code, supporting documents, or both. Include guidance if you have a specific focus.',
  'Check your inputs and settings before generating the report.',
]

export function RequirementList({ title, items }: { title: string; items: Requirement[] }) {
  return (
    <section className="space-y-3">
      <h3 className="text-lg font-semibold">{title}</h3>
      {items.length === 0 && <p>Not evidenced in the supplied artifacts.</p>}
      {items.map((item) => (
        <article className="rounded border p-4 space-y-2" key={item.id}>
          <h4 className="font-semibold">{item.id}: {item.requirement}</h4>
          <p>Acceptance criterion: {item.acceptanceCriterion || 'Not supplied'}</p>
          {item.childRequirements && item.childRequirements.length > 0 && (
            <ul className="ml-5 list-disc">
              {item.childRequirements.map((child, index) => (
                <li key={`${child.name}-${index}`}>
                  <strong>{child.name}:</strong> {child.requirement}
                </li>
              ))}
            </ul>
          )}
          <p className="text-sm">
            {item.evidenceStatus} / {item.implementationEvidenceStatus}
            {' / '}Priority: {item.priority ?? 'Not supplied'}
          </p>
          {item.validationNotes && <p>{item.validationNotes}</p>}
        </article>
      ))}
    </section>
  )
}

function RequirementsResultPage() {
  const { task: resultTaskId, download } = Route.useSearch()
  const navigate = Route.useNavigate()
  const [downloadTaskId] = useState(download ? resultTaskId : undefined)
  useEffect(() => {
    if (download) void navigate({ search: { task: resultTaskId }, replace: true })
  }, [download, navigate, resultTaskId])
  if (!resultTaskId) return <Navigate to="/repositories" search={{ task: undefined }} replace />
  return <AnalysisResults taskId={resultTaskId} automatically={downloadTaskId === resultTaskId}
    onNewAnalysis={() => { void navigate({ to: '/repositories', search: { task: undefined } }) }} />
}

export function AnalysisResults({ taskId, automatically = false, onNewAnalysis }: {
  taskId: string
  automatically?: boolean
  onNewAnalysis: () => void
}) {
  const queryClient = useQueryClient()
  const task = useQuery({
    queryKey: ['requirements-task', taskId],
    queryFn: async () => (await requirementsApi.task(taskId)).data,
    refetchInterval: (query) => ['pending', 'running'].includes(query.state.data?.status ?? '') ? 1000 : false,
  })
  const connections = useQuery({
    queryKey: ['connections'], queryFn: requirementsApi.connections, refetchInterval: 10000,
    enabled: task.data?.status === 'success',
  })
  const cancel = useMutation({
    mutationFn: () => requirementsApi.cancel(taskId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['requirements-task', taskId] }),
  })
  const running = task.data?.status === 'pending' || task.data?.status === 'running'
  const result = task.data?.result?.analysis
  const canonical = task.data?.result?.canonical
  const requirementCount = canonical?.analysisSummary.totalRequirements ?? (result
    ? [...result.highLevelRequirements, ...result.nonFunctionalRequirements]
      .reduce((total, requirement) => total + 1 + (requirement.childRequirements?.length ?? 0), 0)
    : undefined)

  return <div className="page-frame space-y-6">
    <header className="page-header">
      <div className="space-y-2">
        <h1 className="page-title flex items-center gap-3"><FileText className="h-7 w-7 shrink-0 text-primary" aria-hidden="true" />Analysis results</h1>
        <p className="page-description">{canonical?.project.projectName ?? task.data?.metadata?.target_application}</p>
      </div>
      <Button type="button" variant="outline" onClick={onNewAnalysis}>
        <Plus className="mr-2 h-4 w-4" aria-hidden="true" />New analysis
      </Button>
    </header>
    {task.isPending && <p role="status">Loading analysis...</p>}
    {task.isError && <div className="space-y-3">
      <p role="alert">{errorMessage(task.error)}</p>
      <Button type="button" variant="outline" onClick={() => { void task.refetch() }}>Retry status</Button>
    </div>}
    {task.data && <section className="space-y-4 border-y py-6" aria-label="Analysis status">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-xl font-semibold">Analysis status</h2>
        <span className="status-label" data-state={task.data.status}>{task.data.status}</span>
      </div>
      {task.data.message && task.data.message.toLowerCase() !== task.data.status && <p>{task.data.message}</p>}
      <p className="break-all text-sm text-muted-foreground">Task ID: {task.data.task_id}</p>
      {running && <progress aria-label="Analysis progress" className="h-3 w-full accent-primary" max={100} value={task.data.progress} />}
      {task.data.error && <p role="alert" className="whitespace-pre-wrap break-words border-l-4 border-destructive bg-red-50 p-4 text-red-800">{task.data.error}</p>}
      {cancel.isError && <p role="alert">{errorMessage(cancel.error)}</p>}
      {running && <Button variant="outline" disabled={cancel.isPending} onClick={() => cancel.mutate()}>Cancel analysis</Button>}
      {task.data.status === 'success' && canonical && <dl className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <div><dt className="text-muted-foreground">Analysis mode</dt><dd className="mt-1 text-lg font-semibold">{canonical.project.analysisMode}</dd></div>
        <div><dt className="text-muted-foreground">Parent requirements</dt><dd className="mt-1 text-lg font-semibold">{canonical.analysisSummary.parentRequirements}</dd></div>
        <div><dt className="text-muted-foreground">Child requirements</dt><dd className="mt-1 text-lg font-semibold">{canonical.analysisSummary.childRequirements}</dd></div>
        <div><dt className="text-muted-foreground">Implementation verified</dt><dd className="mt-1 text-lg font-semibold">{canonical.project.implementationVerified}</dd></div>
      </dl>}
      {task.data.result?.repository_coverage && <p role="note">
        Analyzed {task.data.result.repository_coverage.retrievedCodeFiles.toLocaleString()} of
        {' '}{task.data.result.repository_coverage.indexedCodeFiles.toLocaleString()} eligible readable code files.
      </p>}
    </section>}
    {task.data?.status === 'success' && result && <DocumentDownload key={taskId} taskId={taskId}
      connectedProjectId={!connections.isError && connections.data?.qtest_connected ? connections.data.qtest_project_id : null}
      connectedModuleId={!connections.isError ? connections.data?.qtest_module_id : null}
      requirementCount={requirementCount} automatically={automatically}
      connectionControls={<ConnectionSettings services={['qtest']} embedded />}
      projectName={canonical?.project.projectName ?? 'Project'} />}
  </div>
}

export function RequirementsPanel({ onTaskChange }: {
  onTaskChange: (taskId: string, automatically: boolean) => void
}) {
  const [step, setStep] = useState(0)
  const stepHeading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { stepHeading.current?.focus() }, [step])
  const [options, setOptions] = useState(initialOptions)
  const [uploads, setUploads] = useState<Uploads>({
    code_files: [], design_files: [], requirements_files: [], story_files: [],
  })
  const [fetchingEvidence, setFetchingEvidence] = useState(false)
  const [validationError, setValidationError] = useState('')
  const [automaticDownload, setAutomaticDownload] = useState(true)
  const connections = useQuery({
    queryKey: ['connections'], queryFn: requirementsApi.connections, refetchInterval: 10000,
  })
  const qtestProjectId = !connections.isError && connections.data?.qtest_connected
    ? connections.data.qtest_project_id : null
  const applications = useQuery({
    queryKey: ['qtest-applications', qtestProjectId, connections.data?.qtest_connection_revision],
    queryFn: ({ signal }) => requirementsApi.qtestApplications(qtestProjectId!, signal),
    enabled: Boolean(qtestProjectId) && step === 0,
    staleTime: 60_000, gcTime: 0, retry: false, refetchOnWindowFocus: false,
  })
  const activeApplications = qtestProjectId && !applications.isError
    && applications.data?.project_id === qtestProjectId ? applications.data.applications : []
  const applicationSuggestions = activeApplications.filter((application) =>
    application.label.toLowerCase().includes(options.target_application.trim().toLowerCase()),
  ).slice(0, 100)
  const models = useQuery({ queryKey: ['model-profiles'], queryFn: requirementsApi.modelProfiles })
  const selectedModel = models.data?.find((model) => model.id === options.model)
  const manualOverrides = options.allow_unverified_parameters === true
  const temperatureEnabled = Boolean(selectedModel && (selectedModel.supports_temperature || manualOverrides))
  const modelDefaults = selectedModel?.defaults
  const config = useQuery({
    queryKey: ['requirements-configuration'],
    queryFn: async () => (await requirementsApi.configuration()).data,
  })
  const submit = useMutation({
    mutationFn: (payload: { options: AnalysisOptions; uploads: Uploads }) =>
      requirementsApi.submit(payload.options, payload.uploads),
    onSuccess: ({ data }) => {
      onTaskChange(data.task_id, automaticDownload)
    },
  })
  const codeSource = options.code_source
  const needsDiagramRenderer = codeSource !== 'uploads' || uploads.code_files.length > 0
  const diagramRendererMissing = config.data?.diagram_renderer_configured === false
  const setCodeSource = (value: AnalysisOptions['code_source']) => {
    setOptions((current) => ({
      ...current, code_source: value, selected_path: undefined,
      repo_url: undefined, branch: undefined, local_path: undefined, indexed_repo_id: undefined,
    }))
    setUploads((current) => ({ ...current, code_files: [] }))
  }

  function validateStep(currentStep: number): string {
    if (currentStep === 0 && !options.target_application.trim()) return 'Enter the target application before continuing.'
    if (currentStep === 0) {
      if (!connections.data?.gateway_connected) return 'Verify and connect AI Gateway on the dashboard before analysis.'
      if (!selectedModel) return 'Select an administrator-configured model.'
      if (options.temperature !== undefined && (!temperatureEnabled
        || !Number.isFinite(options.temperature) || options.temperature < selectedModel.temperature_min
        || options.temperature > selectedModel.temperature_max)) return 'Temperature is outside the selected model\'s configured range.'
      if (options.max_output_tokens !== undefined && (!Number.isSafeInteger(options.max_output_tokens)
        || options.max_output_tokens < 1 || options.max_output_tokens > selectedModel.output_token_reserve)) {
        return 'Maximum output tokens must be a whole number within the selected model\'s output cap.'
      }
      return ''
    }
    if (currentStep !== 1) return ''
    if (options.selected_path && options.analysis_mode === 'FULL') {
      return 'Selected paths require INCREMENTAL or UNKNOWN scope.'
    }
    if (codeSource === 'repository') {
      try {
        const url = new URL(options.repo_url ?? '')
        if (url.protocol !== 'https:' || url.username || url.password) return 'Provide an authorized HTTPS repository URL without credentials.'
      } catch { return 'Provide an authorized HTTPS repository URL.' }
    }
    if (codeSource === 'local' && !options.local_path?.trim()) return 'Enter a server path inside the configured allowed root.'
    if (codeSource === 'uploads' && !Object.values(uploads).some((files) => files.length)) {
      return 'Provide source code, supporting evidence, or both.'
    }
    if (needsDiagramRenderer && diagramRendererMissing) {
      return config.data?.diagram_renderer_issue
        ?? 'Install Node.js 22.12+ and the Mermaid dependencies in frontend, then restart TIP.'
    }
    if (config.data) {
      const files = Object.values(uploads).flat()
      if (files.length > config.data.max_files || files.reduce((total, file) => total + file.size, 0) > config.data.max_upload_bytes) {
        return 'The selected files exceed the backend file-count or combined-size limit.'
      }
    }
    return ''
  }

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (fetchingEvidence || submit.isPending) return
    setValidationError('')
    submit.reset()
    for (let currentStep = 0; currentStep <= step; currentStep += 1) {
      const error = validateStep(currentStep)
      if (error) {
        setStep(currentStep)
        setValidationError(error)
        return
      }
    }
    if (step < wizardSteps.length - 1) {
      setStep(step + 1)
      return
    }
    submit.mutate({
      options,
      uploads,
    })
  }

  return (
    <div className="page-frame space-y-4">
      <header className="page-header">
        <h1 className="page-title flex items-center gap-3">
          <FileText className="h-7 w-7 shrink-0 text-primary" aria-hidden="true" />Generate requirements
        </h1>
      </header>
      {config.isError && <p role="alert">Backend configuration unavailable: {errorMessage(config.error)}</p>}
      {config.data?.analysis_prompts_configured === false && (
        <p role="alert" className="rounded border border-amber-500 p-3">
          {config.data.analysis_prompt_issue ?? 'The backend analysis prompt is missing or unreadable.'}
        </p>
      )}
      {diagramRendererMissing && (
        <p role="alert" className="rounded border border-amber-500 p-3">
          Code-based analysis requires embedded UML images; TIP will not publish text-only UML reports.
          {' '}{config.data?.diagram_renderer_issue
            ?? 'Install Node.js 22.12+ and the Mermaid dependencies in frontend, then restart TIP.'}
        </p>
      )}
      {config.data && !config.data.gateway_configured && (
        <p role="alert" className="rounded border border-amber-500 p-3">
          The backend AI gateway endpoint is not configured. Set TIP_GATEWAY_URL to the complete completion endpoint.
        </p>
      )}
      {config.data?.gateway_configured && !config.data.gateway_auth_configured && (
        <p role="alert" className="rounded border border-amber-500 p-3">
          Verify and connect AI Gateway on the dashboard before analysis.
        </p>
      )}
      {config.data && !config.data.persistence_configured && (
        <p role="alert" className="rounded border border-amber-500 p-3">
          SQLite result storage is unavailable. Check that the backend data directory is writable.
        </p>
      )}
      <nav aria-label="Requirements progress" className="border-b">
        <ol className="grid grid-cols-3 gap-3">
          {wizardSteps.map((label, index) => <li key={label}
            aria-label={label}
            aria-current={step === index ? 'step' : undefined}
            className={`flex min-w-0 items-center gap-2 border-b-2 py-3 text-sm md:gap-3 ${step === index ? 'border-primary font-semibold text-primary' : 'border-transparent text-muted-foreground'}`}>
            <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border ${index <= step
              ? 'border-primary bg-primary text-primary-foreground' : 'bg-background'}`} aria-hidden="true">
              {index < step ? <Check className="h-4 w-4" /> : index + 1}
            </span><span className="hidden min-w-0 md:inline">{label}</span>
            <span className="min-w-0 md:hidden">{['Scope', 'Evidence', 'Review'][index]}</span>
          </li>)}
        </ol>
      </nav>
      <div className={step === 0 ? 'sr-only' : 'space-y-1'}>
        <h2 ref={stepHeading} tabIndex={-1} className="text-xl font-semibold outline-none">
          <span className="text-sm font-normal text-muted-foreground">Step {step + 1} of {wizardSteps.length}: </span>{wizardSteps[step]}
        </h2>
        <p className="text-sm text-muted-foreground">{stepDescriptions[step]}</p>
      </div>
      <form onSubmit={onSubmit} noValidate aria-describedby={validationError ? 'wizard-error' : undefined}>
        <fieldset disabled={submit.isPending || fetchingEvidence}
          className={`min-w-0 disabled:opacity-70 ${step === 0 ? 'grid items-start gap-4 lg:grid-cols-2 lg:gap-x-10' : 'space-y-6'}`}>
          <div hidden={step !== 0} className="min-w-0">
          <section className="space-y-4" aria-label="Application and analysis scope">
            <h3 className="text-lg font-semibold">Application and scope</h3>
            <div className="space-y-4">
              <div className="space-y-2">
                <Label htmlFor="application">Target application</Label>
                <div className="flex min-w-0 items-center gap-2">
                  <Input id="application" required maxLength={200} value={options.target_application}
                    className="min-w-0 flex-1" list={qtestProjectId ? 'qtest-applications' : undefined}
                    onChange={(e) => setOptions({ ...options, target_application: e.target.value })} />
                  {qtestProjectId && <Button type="button" variant="outline" size="icon"
                    className="shrink-0" title="Refresh qTest applications" aria-label="Refresh qTest applications"
                    disabled={applications.isFetching} onClick={() => { void applications.refetch() }}>
                    <RotateCcw className={`h-4 w-4 ${applications.isFetching ? 'animate-spin motion-reduce:animate-none' : ''}`} aria-hidden="true" />
                  </Button>}
                </div>
                {qtestProjectId && <>
                  <datalist id="qtest-applications">
                    {applicationSuggestions.map((application) => <option key={application.label} value={application.label} />)}
                  </datalist>
                  {applications.isFetching ? <p className="text-xs text-muted-foreground" role="status">Loading qTest applications...</p>
                    : applications.isError ? <p className="text-xs text-destructive" role="alert">
                      Could not load qTest applications: {errorMessage(applications.error)}
                    </p> : applications.isSuccess && <p className="text-xs text-muted-foreground" role="status">
                      {activeApplications.length} active qTest application{activeApplications.length === 1 ? '' : 's'}
                    </p>}
                </>}
              </div>
              <div className="space-y-2">
                <Label htmlFor="analysis-mode">Scope</Label>
                <Select id="analysis-mode" value={options.analysis_mode}
                  onChange={(e) => setOptions({ ...options, analysis_mode: e.target.value as AnalysisOptions['analysis_mode'] })}>
                  <option value="INCREMENTAL">Incremental: selected artifacts</option>
                  <option value="FULL">Full: complete supplied scope</option>
                  <option value="UNKNOWN">Unknown completeness</option>
                </Select>
              </div>
              <div className="space-y-2 border-t pt-3">
                <Label htmlFor="memory-project-id">Project ID for draft memories (optional)</Label>
                <Input id="memory-project-id" maxLength={200} value={options.memory_project_id ?? ''}
                  onChange={(e) => setOptions({ ...options, memory_project_id: e.target.value || undefined })} />
                <p className="text-sm text-muted-foreground">Leave blank to disable saving.</p>
              </div>
            </div>
          </section>
          </div>
          <div hidden={step !== 1} className="space-y-4">
          <div className="grid items-start gap-8 lg:grid-cols-2">
          <section aria-label="Source code inputs" className="min-w-0 space-y-5">
            <h3 className="text-xl font-semibold">Source code</h3>
            <div className="space-y-4">
              <Label htmlFor="code-source">Source</Label>
              <Select id="code-source" value={codeSource}
                onChange={(e) => setCodeSource(e.target.value as AnalysisOptions['code_source'])}>
                <option value="uploads">Upload files, folder, or ZIP</option>
                <option value="repository">Git repository</option>
                {config.data?.server_directories_enabled && <option value="local">Allowed server directory</option>}
              </Select>
              {codeSource === 'uploads' && <>
                <div className="grid gap-3 sm:grid-cols-3" role="group" aria-label="Upload type">
                  {([
                    { value: 'LOCAL_FILES', label: 'Files', icon: Files },
                    { value: 'LOCAL_FOLDER', label: 'Folder', icon: FolderOpen },
                    { value: 'ARCHIVE', label: 'ZIP archive', icon: FileArchive },
                  ] as const).map(({ value, label, icon: Icon }) => (
                    <Button key={value} type="button" variant="outline"
                      aria-pressed={options.upload_kind === value}
                      className={`gap-2 border-2 ${options.upload_kind === value
                        ? 'border-primary bg-primary/5 text-primary hover:bg-primary/10'
                        : 'border-input text-foreground hover:bg-accent'}`}
                      onClick={() => {
                        if (options.upload_kind !== value) {
                          setOptions({ ...options, upload_kind: value })
                          setUploads({ ...uploads, code_files: [] })
                        }
                      }}>
                      <Icon className="h-5 w-5" aria-hidden="true" />{label}
                    </Button>
                  ))}
                </div>
                <FileUpload key={options.upload_kind} id="code-files"
                  compact
                  title={options.upload_kind === 'LOCAL_FOLDER' ? 'Code folder' : options.upload_kind === 'ARCHIVE' ? 'Code archive' : 'Code files'}
                  action={options.upload_kind === 'LOCAL_FOLDER' ? 'Upload folder' : options.upload_kind === 'ARCHIVE' ? 'Upload ZIP' : 'Upload code'}
                  icon={options.upload_kind === 'LOCAL_FOLDER' ? FolderOpen : options.upload_kind === 'ARCHIVE' ? FileArchive : Code2}
                  accept={options.upload_kind === 'ARCHIVE' ? '.zip' : undefined}
                  folder={options.upload_kind === 'LOCAL_FOLDER'}
                  files={uploads.code_files}
                  onChange={(files) => setUploads({ ...uploads, code_files: files })} />
              </>}
              {codeSource === 'repository' && <div className="grid gap-4 md:grid-cols-2">
                <div className="space-y-2 md:col-span-2">
                  <Label htmlFor="repo-url">Authorized HTTPS repository URL</Label>
                  <Input id="repo-url" type="url" required placeholder="https://github.com/owner/repository.git"
                    value={options.repo_url ?? ''} onChange={(e) => setOptions({ ...options, repo_url: e.target.value })} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="branch">Branch (optional)</Label>
                  <Input id="branch" value={options.branch ?? ''} onChange={(e) => setOptions({ ...options, branch: e.target.value || undefined })} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="selected-path">Selected subdirectory (optional)</Label>
                  <Input id="selected-path" placeholder="e.g. src/application"
                    value={options.selected_path ?? ''} onChange={(e) => setOptions({ ...options, selected_path: e.target.value || undefined })} />
                </div>
              </div>}
              {codeSource === 'local' && <div className="space-y-2">
                <Label htmlFor="local-path">Server path inside the configured allowed root</Label>
                <Input id="local-path" required value={options.local_path ?? ''}
                  onChange={(e) => setOptions({ ...options, local_path: e.target.value })} />
              </div>}
            </div>
          </section>
          <SupportingEvidence uploads={uploads} onChange={setUploads} onBusyChange={setFetchingEvidence} />
          </div>
          <section aria-label="Analysis guidance" className="border-t py-6">
            <div className="space-y-3">
              <Label htmlFor="analysis-focus">Enter your prompt to guide the analysis process</Label>
              <textarea id="analysis-focus" maxLength={2000} rows={4}
                aria-describedby="analysis-focus-help analysis-focus-count"
                placeholder="For example: focus on validation rules, error handling, and audit requirements."
                className="w-full resize-y rounded-md border border-input bg-background p-3 text-sm"
                value={options.focus ?? ''}
                onChange={(event) => setOptions({ ...options, focus: event.target.value || undefined })} />
              <div className="flex flex-wrap items-start justify-between gap-2 text-xs text-muted-foreground">
                <p id="analysis-focus-help">Optional guidance for the model. All supplied evidence will still be analyzed.</p>
                <p id="analysis-focus-count">{(options.focus ?? '').length.toLocaleString()} / 2,000 characters</p>
              </div>
            </div>
          </section>
          </div>
          <section hidden={step !== 0} className="min-w-0 space-y-4 border-t pt-5 lg:border-l lg:border-t-0 lg:pl-10 lg:pt-0" aria-label="Model settings">
            {models.isError && <p role="alert">Model profiles unavailable: {errorMessage(models.error)}</p>}
            {connections.isError && <p role="alert">Connection status unavailable: {errorMessage(connections.error)}</p>}
            <h3 className="text-lg font-semibold">Model settings</h3>
            <div className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="analysis-model">Model</Label>
              <Select id="analysis-model" value={options.model ?? ''}
                onChange={(event) => setOptions({ ...options, model: event.target.value || undefined,
                  temperature: undefined, max_output_tokens: undefined, allow_unverified_parameters: undefined })}>
                <option value="">Select a model</option>
                {models.data?.map((model) => <option key={model.id} value={model.id}>{model.id}</option>)}
              </Select>
            </div>
            {models.data?.length === 0 && <p role="alert">No administrator-configured models are available.</p>}
            {selectedModel && <dl className="grid grid-cols-3 gap-3 border-y py-3 text-sm tabular-nums">
              <div><dt className="text-xs text-muted-foreground">Input budget</dt><dd className="mt-1 font-semibold">{selectedModel.input_token_budget.toLocaleString()}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Output reserve</dt><dd className="mt-1 font-semibold">{selectedModel.output_token_reserve.toLocaleString()}</dd></div>
              <div><dt className="text-xs text-muted-foreground">Context limit</dt><dd className="mt-1 font-semibold">{selectedModel.context_token_limit.toLocaleString()}</dd></div>
            </dl>}
            <div className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="temperature">Temperature</Label>
                <Input id="temperature" type="number" step="0.1" min={selectedModel?.temperature_min} max={selectedModel?.temperature_max}
                  disabled={!temperatureEnabled} aria-describedby="temperature-capability"
                  value={options.temperature ?? modelDefaults?.temperature ?? ''} placeholder="Gateway default"
                  onChange={(event) => setOptions({ ...options, temperature: event.target.value === '' ? undefined : event.target.valueAsNumber })} />
                <p id="temperature-capability" className="text-sm text-muted-foreground">{temperatureEnabled
                  ? `Range: ${selectedModel?.temperature_min} to ${selectedModel?.temperature_max}` : 'Not enabled in this model profile.'}</p>
              </div>
              <div className="space-y-2">
                <Label htmlFor="max-output-tokens">Maximum output tokens</Label>
                <Input id="max-output-tokens" type="number" step="1" min="1" max={selectedModel?.output_token_reserve}
                  disabled={!selectedModel} value={options.max_output_tokens ?? modelDefaults?.max_output_tokens ?? selectedModel?.output_token_reserve ?? ''}
                  placeholder={selectedModel ? `Default: ${selectedModel.output_token_reserve.toLocaleString()}` : 'Select a model'}
                  onChange={(event) => setOptions({ ...options, max_output_tokens: event.target.value === '' ? undefined : event.target.valueAsNumber })} />
                {selectedModel && <p className="text-sm text-muted-foreground">Per-request cap: {selectedModel.output_token_reserve.toLocaleString()} tokens</p>}
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <label className="flex items-center gap-2 text-sm font-medium">
                <input type="checkbox" className="h-4 w-4 shrink-0" disabled={!selectedModel} checked={manualOverrides}
                  aria-describedby={manualOverrides ? 'manual-parameters-status' : undefined}
                  onChange={(event) => setOptions({ ...options, allow_unverified_parameters: event.target.checked || undefined,
                    temperature: event.target.checked || selectedModel?.supports_temperature ? options.temperature : undefined })} />
                Manual temperature override
              </label>
              <Button type="button" variant="ghost" size="icon" disabled={!selectedModel}
                title="Reset model settings" aria-label="Reset model settings"
                onClick={() => { setOptions({ ...options, temperature: undefined, max_output_tokens: undefined,
                  allow_unverified_parameters: undefined }); setValidationError('') }}>
                <RotateCcw className="h-4 w-4" aria-hidden="true" />
              </Button>
            </div>
            {manualOverrides && <p id="manual-parameters-status" className="text-sm text-amber-800" role="status">
              Unverified temperature enabled. The gateway may reject unsupported values.
            </p>}
            </div>
          </section>
          <section hidden={step !== 2} className="space-y-5 border-y py-6">
            <dl className="grid gap-x-6 gap-y-4 text-sm sm:grid-cols-2 [&_dd]:mt-1 [&_dd]:font-medium">
              <div><dt className="text-sm text-muted-foreground">Target application</dt><dd className="break-words">{options.target_application}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Scope</dt><dd>{options.analysis_mode}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Project ID for draft memories</dt><dd className="break-words">{options.memory_project_id || 'Not supplied'}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Source</dt><dd className="break-all">{options.repo_url || options.local_path || options.upload_kind}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Selected subdirectory</dt><dd className="break-all">{options.selected_path || 'Not supplied'}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Branch</dt><dd>{options.branch || 'Default'}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Model</dt><dd className="break-all">{options.model}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Parameter validation</dt><dd>{manualOverrides ? 'Manual temperature override; gateway support unverified' : 'Configured model capabilities'}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Temperature</dt><dd>{temperatureEnabled ? options.temperature ?? modelDefaults?.temperature ?? 'Gateway default' : 'Not enabled; omitted'}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Maximum output tokens</dt><dd>{(options.max_output_tokens ?? modelDefaults?.max_output_tokens ?? selectedModel?.output_token_reserve)?.toLocaleString()}</dd></div>
              <div><dt className="text-sm text-muted-foreground">Analysis prompt</dt><dd className="whitespace-pre-wrap break-words">{options.focus || 'Not supplied'}</dd></div>
            </dl>
            <div className="grid gap-4 sm:grid-cols-2">
              {Object.entries(uploads).map(([group, files]) => <div key={group} className="min-w-0">
                <h3 className="font-semibold">{{ code_files: 'Source code', design_files: 'Design documents', requirements_files: 'Existing requirements', story_files: 'Jira stories' }[group]} ({files.length})</h3>
                <ul className="max-h-36 overflow-auto text-sm">{files.map((file: File, index: number) => <li className="break-all" key={index}>{file.webkitRelativePath || file.name}</li>)}</ul>
              </div>)}
            </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={automaticDownload}
              onChange={(event) => setAutomaticDownload(event.target.checked)} />
            Automatically download the final requirements DOCX when analysis finishes
          </label>
          </div>
          </section>
          <div className="wizard-actions lg:col-span-2" data-step={step}>
          <Button type="button" variant="outline" disabled={step === 0}
            onClick={() => { setStep(step - 1); setValidationError('') }}>
            <ArrowLeft className="mr-2 h-4 w-4" aria-hidden="true" />Back
          </Button>
          {step < wizardSteps.length - 1 ? <Button type="submit">Continue<ArrowRight className="ml-2 h-4 w-4" aria-hidden="true" /></Button>
            : <Button type="submit" className="shadow-sm"
            disabled={!config.data?.gateway_configured || !config.data?.gateway_auth_configured
              || !connections.data?.gateway_connected || !selectedModel
              || !config.data?.persistence_configured || config.data?.analysis_prompts_configured === false
              || (needsDiagramRenderer && diagramRendererMissing)}>
            {submit.isPending ? 'Uploading...' : 'Generate requirements'}
          </Button>}
          </div>
        </fieldset>
      </form>
      {(validationError || submit.isError) && (
        <p id="wizard-error" role="alert" className="whitespace-pre-wrap break-words rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {validationError || errorMessage(submit.error)}
        </p>
      )}
    </div>
  )
}
