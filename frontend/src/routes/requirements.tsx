import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createFileRoute, Navigate } from '@tanstack/react-router'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, ArrowRight, Check, Code2, FileArchive, FileText, Files, FolderOpen, RotateCcw, Sheet, Trash2 } from 'lucide-react'
import { FileUpload } from '../components/file-upload'
import { DocumentDownload } from '../components/document-download'
import { Button } from '../components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '../components/ui/card'
import { Input } from '../components/ui/input'
import { Label } from '../components/ui/label'
import { Select } from '../components/ui/select'
import {
  requirementsApi, errorMessage, type AnalysisOptions,
  type Requirement, type Uploads,
} from '../lib/requirements-api'

export const Route = createFileRoute('/requirements')({
  validateSearch: (search: Record<string, unknown>): { task?: string } => ({
    task: typeof search.task === 'string' ? search.task : undefined,
  }),
  component: RequirementsRedirect,
})

type WizardOptions = Omit<AnalysisOptions, 'request_timeout_seconds' | 'top_p' | 'reasoning_effort' | 'verbosity'>

const initialOptions: WizardOptions = {
  target_application: '',
  analysis_mode: 'INCREMENTAL',
  code_source: 'uploads',
  upload_kind: 'LOCAL_FILES',
  jira_issue_keys: [],
}

const wizardSteps = ['Application and scope', 'Source and supporting evidence', 'Model settings', 'Review and generate']
const stepDescriptions = [
  'Name your application and choose the scope of this analysis.',
  'Add source code, supporting documents, or both. Include guidance if you have a specific focus.',
  'Choose one model, then adjust the basic settings if needed.',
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

function RequirementsRedirect() {
  const { task } = Route.useSearch()
  return <Navigate
    to="/repositories"
    search={{ task }}
    replace
  />
}

export function RequirementsPanel({
  taskId,
  onTaskChange,
}: {
  taskId?: string
  onTaskChange: (taskId: string | undefined) => void
}) {
  const selectedTask = taskId
  const queryClient = useQueryClient()
  const [step, setStep] = useState(0)
  const stepHeading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { stepHeading.current?.focus() }, [step])
  const [options, setOptions] = useState(initialOptions)
  const [uploads, setUploads] = useState<Uploads>({
    code_files: [], design_files: [], requirements_files: [], story_files: [],
  })
  const [jiraKeys, setJiraKeys] = useState('')
  const [validationError, setValidationError] = useState('')
  const [historyMessage, setHistoryMessage] = useState('')
  const [automaticDownload, setAutomaticDownload] = useState(true)
  const [downloadTaskId, setDownloadTaskId] = useState<string>()
  const connections = useQuery({
    queryKey: ['connections'], queryFn: requirementsApi.connections, refetchInterval: 10000,
  })
  const models = useQuery({ queryKey: ['model-profiles'], queryFn: requirementsApi.modelProfiles })
  const selectedModel = models.data?.find((model) => model.id === options.model)
  const manualOverrides = options.allow_unverified_parameters === true
  const temperatureEnabled = Boolean(selectedModel && (selectedModel.supports_temperature || manualOverrides))
  const modelDefaults = selectedModel?.defaults
  const config = useQuery({
    queryKey: ['requirements-configuration'],
    queryFn: async () => (await requirementsApi.configuration()).data,
  })
  const task = useQuery({
    queryKey: ['requirements-task', selectedTask],
    queryFn: async () => (await requirementsApi.task(selectedTask!)).data,
    enabled: Boolean(selectedTask),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'pending' || status === 'running' ? 1000 : false
    },
  })
  const history = useQuery({
    queryKey: ['requirements-history'],
    queryFn: async () => (await requirementsApi.tasks()).data.tasks,
    refetchInterval: 5000,
  })
  const submit = useMutation({
    mutationFn: (payload: { options: AnalysisOptions; uploads: Uploads }) =>
      requirementsApi.submit(payload.options, payload.uploads),
    onSuccess: async ({ data }) => {
      setDownloadTaskId(automaticDownload ? data.task_id : undefined)
      onTaskChange(data.task_id)
      await queryClient.invalidateQueries({ queryKey: ['requirements-history'] })
    },
  })
  const cancel = useMutation({
    mutationFn: () => requirementsApi.cancel(selectedTask!),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['requirements-task', selectedTask] })
      await queryClient.invalidateQueries({ queryKey: ['requirements-history'] })
    },
  })
  const clearHistory = useMutation({
    mutationFn: requirementsApi.clearAnalysisHistory,
    onSuccess: async ({ data }) => {
      if (selectedTask && data.deleted_task_ids.includes(selectedTask)) {
        onTaskChange(undefined)
      }
      setHistoryMessage(
        `Cleared ${data.deleted_count} saved ${data.deleted_count === 1 ? 'analysis' : 'analyses'}. `
        + `${data.active_count} active ${data.active_count === 1 ? 'analysis was' : 'analyses were'} kept. `
        + 'Indexed repositories were not changed.',
      )
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['requirements-history'] }),
        queryClient.invalidateQueries({ queryKey: ['requirements-task'] }),
      ])
    },
  })
  const running = task.data?.status === 'pending' || task.data?.status === 'running'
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
    if (currentStep === 0) {
      if (!options.target_application.trim()) return 'Enter the target application before continuing.'
      return ''
    }
    const keys = jiraKeys.split(/[\s,;]+/).filter(Boolean)
    if (currentStep === 2) {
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
    if (keys.some((key) => !/^[A-Za-z][A-Za-z0-9_]*-\d+$/.test(key))) {
      return 'Use Jira issue keys such as TIP-123, separated by commas or spaces.'
    }
    if (keys.length > 20) return 'Import at most 20 Jira issue keys per analysis.'
    if (keys.length && !connections.data?.jira_connected) return 'Verify and connect Jira on the dashboard before importing stories.'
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
    if (codeSource === 'uploads' && !Object.values(uploads).some((files) => files.length) && !keys.length) {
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
    setValidationError('')
    submit.reset()
    cancel.reset()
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
      options: { ...options, jira_issue_keys: jiraKeys.split(/[\s,;]+/).filter(Boolean) },
      uploads,
    })
  }

  const result = task.data?.result?.analysis
  const canonical = task.data?.result?.canonical
  const analysisHistory = history.data?.filter((item) => item.metadata?.kind === 'analysis') ?? []
  function clearPreviousAnalyses() {
    if (!analysisHistory.length || clearHistory.isPending) return
    const confirmed = window.confirm(
      'Clear saved analysis history and its generated outputs? Indexed repository data will be kept.',
    )
    if (!confirmed) return
    setHistoryMessage('')
    clearHistory.mutate()
  }
  return (
    <div className="mx-auto w-full max-w-7xl space-y-6">
      <header className="space-y-2">
        <h1 className="flex items-center gap-3 text-2xl font-semibold sm:text-3xl">
          <FileText className="h-7 w-7 shrink-0 text-primary" aria-hidden="true" />Generate requirements
        </h1>
        <p className="max-w-3xl text-muted-foreground">
          Provide source code, supporting evidence, or both. At least one input is required.
        </p>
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
      <nav aria-label="Requirements progress" className="rounded-xl border bg-card p-2">
        <ol className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          {wizardSteps.map((label, index) => <li key={label}
            aria-current={step === index ? 'step' : undefined}
            className={`flex items-center gap-3 rounded-lg px-3 py-3 text-sm ${step === index ? 'bg-secondary font-semibold text-primary' : 'text-muted-foreground'}`}>
            <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border ${index <= step
              ? 'border-primary bg-primary text-primary-foreground' : 'bg-background'}`} aria-hidden="true">
              {index < step ? <Check className="h-4 w-4" /> : index + 1}
            </span>{label}
          </li>)}
        </ol>
      </nav>
      <div className="space-y-1">
        <h2 ref={stepHeading} tabIndex={-1} className="text-xl font-semibold outline-none">
          <span className="text-sm font-normal text-muted-foreground">Step {step + 1} of {wizardSteps.length}: </span>{wizardSteps[step]}
        </h2>
        <p className="text-sm text-muted-foreground">{stepDescriptions[step]}</p>
      </div>
      <form onSubmit={onSubmit} noValidate aria-describedby={validationError ? 'wizard-error' : undefined}>
        <fieldset disabled={submit.isPending || running} className="space-y-4 disabled:opacity-70">
          <div hidden={step !== 0}>
          <Card>
            <CardHeader className="p-4 pb-3"><CardTitle>Application and analysis scope</CardTitle></CardHeader>
            <CardContent className="grid gap-4 px-4 pb-4 md:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="application">Target application</Label>
                <Input id="application" required maxLength={200} value={options.target_application}
                  onChange={(e) => setOptions({ ...options, target_application: e.target.value })} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="analysis-mode">Scope</Label>
                <Select id="analysis-mode" value={options.analysis_mode}
                  onChange={(e) => setOptions({ ...options, analysis_mode: e.target.value as AnalysisOptions['analysis_mode'] })}>
                  <option value="INCREMENTAL">Incremental: selected artifacts only</option>
                  <option value="FULL">Full: I am supplying the complete selected scope (within model limits)</option>
                  <option value="UNKNOWN">Unknown completeness</option>
                </Select>
              </div>
              <div className="space-y-2 border-t pt-4 md:col-span-2">
                <Label htmlFor="memory-project-id">Project ID for draft memories (optional)</Label>
                <Input id="memory-project-id" className="max-w-xl" maxLength={200} value={options.memory_project_id ?? ''}
                  onChange={(e) => setOptions({ ...options, memory_project_id: e.target.value || undefined })} />
                <p className="text-sm text-muted-foreground">Reuse an ID to save draft requirements locally. Leave blank to disable saving.</p>
              </div>
            </CardContent>
          </Card>
          </div>
          <div hidden={step !== 1} className="space-y-4">
          <div className="grid items-start gap-4 lg:grid-cols-2">
          <Card role="region" aria-label="Source code inputs">
            <CardHeader className="p-4 pb-3"><CardTitle>Source code</CardTitle></CardHeader>
            <CardContent className="space-y-3 px-4 pb-4">
              <Label htmlFor="code-source">Source</Label>
              <Select id="code-source" value={codeSource}
                onChange={(e) => setCodeSource(e.target.value as AnalysisOptions['code_source'])}>
                <option value="uploads">Upload files, folder, or ZIP</option>
                <option value="repository">GitHub / GitLab / Bitbucket repository</option>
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
            </CardContent>
          </Card>
          <Card role="region" aria-label="Supporting evidence inputs">
            <CardHeader className="p-4 pb-3"><CardTitle>Supporting evidence</CardTitle></CardHeader>
            <CardContent className="space-y-4 px-4 pb-4">
              <div className="grid gap-3">
                <FileUpload id="design-files" title="Design documents" action="Upload designs"
                  compact
                  formats="DOCX, PDF, TXT, MD" accept=".docx,.pdf,.txt,.md" icon={FileText}
                  files={uploads.design_files}
                  onChange={(files) => setUploads({ ...uploads, design_files: files })} />
                <FileUpload id="requirements-files" title="Existing requirements" action="Upload Excel"
                  compact
                  formats="XLSX, XLS" accept=".xlsx,.xls" icon={Sheet}
                  files={uploads.requirements_files}
                  onChange={(files) => setUploads({ ...uploads, requirements_files: files })} />
                <FileUpload id="story-files" title="Jira stories" action="Upload evidence"
                  compact
                  formats="JSON, TXT, MD" accept=".json,.txt,.md" icon={Files}
                  files={uploads.story_files}
                  onChange={(files) => setUploads({ ...uploads, story_files: files })} />
              </div>
              {config.data?.jira_configured && <div className="space-y-2">
                <Label htmlFor="jira-keys">Jira story keys (optional)</Label>
                <Input id="jira-keys" placeholder="TIP-123, TIP-456" value={jiraKeys}
                  onChange={(e) => setJiraKeys(e.target.value)} />
              </div>}
            </CardContent>
          </Card>
          </div>
          <Card role="region" aria-label="Analysis guidance">
            <CardContent className="space-y-3 p-4">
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
            </CardContent>
          </Card>
          </div>
          <section hidden={step !== 2} className="space-y-4">
            {models.isError && <p role="alert">Model profiles unavailable: {errorMessage(models.error)}</p>}
            {connections.isError && <p role="alert">Connection status unavailable: {errorMessage(connections.error)}</p>}
            <Card>
            <CardContent className="space-y-5 p-4 sm:p-5">
            <div className="max-w-xl space-y-2">
              <Label htmlFor="analysis-model">Model</Label>
              <Select id="analysis-model" value={options.model ?? ''}
                onChange={(event) => setOptions({ ...options, model: event.target.value || undefined,
                  temperature: undefined, max_output_tokens: undefined, allow_unverified_parameters: undefined })}>
                <option value="">Select a model</option>
                {models.data?.map((model) => <option key={model.id} value={model.id}>{model.id}</option>)}
              </Select>
            </div>
            {models.data?.length === 0 && <p role="alert">No administrator-configured models are available.</p>}
            {selectedModel && <dl className="grid grid-cols-3 gap-3 rounded-lg bg-background p-3 sm:p-4">
              <div><dt className="min-h-8 text-xs text-muted-foreground sm:min-h-0">Input-token budget</dt><dd className="mt-1 font-medium">{selectedModel.input_token_budget.toLocaleString()}</dd></div>
              <div><dt className="min-h-8 text-xs text-muted-foreground sm:min-h-0">Output-token reserve</dt><dd className="mt-1 font-medium">{selectedModel.output_token_reserve.toLocaleString()}</dd></div>
              <div><dt className="min-h-8 text-xs text-muted-foreground sm:min-h-0">Context limit</dt><dd className="mt-1 font-medium">{selectedModel.context_token_limit.toLocaleString()}</dd></div>
            </dl>}
            <label className="flex items-start gap-2 text-sm font-medium">
              <input type="checkbox" className="mt-1 h-4 w-4 shrink-0" disabled={!selectedModel} checked={manualOverrides}
                aria-describedby="manual-parameters-status"
                onChange={(event) => setOptions({ ...options, allow_unverified_parameters: event.target.checked || undefined,
                  temperature: event.target.checked || selectedModel?.supports_temperature ? options.temperature : undefined })} />
              Manual temperature override
            </label>
            <p id="manual-parameters-status" className="text-sm text-muted-foreground" role="status">
              {manualOverrides ? 'Unverified temperature enabled. The gateway may reject unsupported values.' : 'Model profile capability checks active.'}
            </p>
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
            <Button type="button" variant="ghost" size="sm" disabled={!selectedModel} className="gap-2"
              onClick={() => { setOptions({ ...options, temperature: undefined, max_output_tokens: undefined,
                allow_unverified_parameters: undefined }); setValidationError('') }}>
              <RotateCcw className="h-4 w-4" aria-hidden="true" />Reset model settings
            </Button>
            </CardContent>
            </Card>
          </section>
          <section hidden={step !== 3} className="space-y-4">
            <Card>
            <CardContent className="space-y-5 p-4 sm:p-5">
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
              <div><dt className="text-sm text-muted-foreground">Jira stories</dt><dd className="break-words">{jiraKeys || 'Not supplied'}</dd></div>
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
            </CardContent>
            </Card>
          </section>
          <div className="flex items-center justify-between gap-3 rounded-xl border bg-card p-4">
          <Button type="button" variant="outline" disabled={step === 0}
            onClick={() => { setStep(step - 1); setValidationError('') }}>
            <ArrowLeft className="mr-2 h-4 w-4" aria-hidden="true" />Back
          </Button>
          {step < 3 ? <Button type="submit">Continue<ArrowRight className="ml-2 h-4 w-4" aria-hidden="true" /></Button>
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
      {(validationError || submit.isError || cancel.isError) && (
        <p id="wizard-error" role="alert" className="whitespace-pre-wrap break-words rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {validationError || errorMessage(submit.error || cancel.error)}
        </p>
      )}
      {task.isError && <p role="alert">{errorMessage(task.error)}</p>}
      {task.data && <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3 space-y-0">
          <CardTitle>Analysis status</CardTitle>
          <span className="rounded-full bg-secondary px-3 py-1 text-sm font-medium capitalize text-secondary-foreground">
            {task.data.status}
          </span>
        </CardHeader>
        <CardContent className="space-y-3">
          {task.data.message && task.data.message.toLowerCase() !== task.data.status && <p>{task.data.message}</p>}
          <p className="break-all text-xs text-muted-foreground">Task ID: {task.data.task_id}</p>
          {task.data.result?.repository_coverage && (
            <p role="note" className="text-sm">
              Analyzed {task.data.result.repository_coverage.retrievedCodeFiles.toLocaleString()} of
              {' '}{task.data.result.repository_coverage.indexedCodeFiles.toLocaleString()} eligible readable code files
              {' '}across {task.data.result.repository_coverage.analysisBatchCount.toLocaleString()} bounded model batches.
            </p>
          )}
          {running && <progress aria-label="Analysis progress" className="h-2 w-full accent-primary" max={100} value={task.data.progress} />}
          {task.data.error && <p role="alert" className="whitespace-pre-wrap break-words rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{task.data.error}</p>}
          {running && <Button variant="outline" disabled={cancel.isPending} onClick={() => cancel.mutate()}>Cancel analysis</Button>}
          {task.data.status === 'success' && canonical && (
            <div className="grid gap-2 rounded border p-3 text-sm sm:grid-cols-2">
              <p>Analysis mode: {canonical.project.analysisMode}</p>
              <p>Parent requirements: {canonical.analysisSummary.parentRequirements}</p>
              <p>Child requirements: {canonical.analysisSummary.childRequirements}</p>
              <p>Implementation verified: {canonical.project.implementationVerified}</p>
            </div>
          )}
          {task.data.status === 'success' && result && <DocumentDownload key={task.data.task_id} taskId={task.data.task_id}
            connectedProjectId={!connections.isError && connections.data?.qtest_connected ? connections.data.qtest_project_id : null}
            connectedModuleId={!connections.isError ? connections.data?.qtest_module_id : null}
            requirementCount={canonical?.requirements.length}
            automatically={downloadTaskId === task.data.task_id}
            projectName={canonical?.project.projectName ?? 'Project'} />}
        </CardContent>
      </Card>}
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-4 space-y-0">
          <div className="space-y-1">
            <CardTitle>Previous analyses</CardTitle>
            <p className="text-sm text-muted-foreground">
              Open a saved report, or clear reports and outputs without removing indexed repositories.
            </p>
          </div>
          <Button type="button" variant="outline"
            className="border-red-200 text-destructive hover:bg-red-50"
            disabled={!analysisHistory.length || history.isPending || clearHistory.isPending}
            onClick={clearPreviousAnalyses}>
            <Trash2 className="mr-2 h-4 w-4" aria-hidden="true" />
            {clearHistory.isPending ? 'Clearing…' : 'Clear analysis history'}
          </Button>
        </CardHeader>
        <CardContent className="space-y-3">
          {history.isError && <p role="alert">{errorMessage(history.error)}</p>}
          {clearHistory.isError && <p role="alert">{errorMessage(clearHistory.error)}</p>}
          {historyMessage && <p role="status">{historyMessage}</p>}
          {history.data && analysisHistory.length === 0 && (
            <p className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
              No previous analyses.
            </p>
          )}
          <div className="max-h-80 overflow-y-auto">
          {analysisHistory.map((item) => (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b py-3 last:border-b-0"
              key={item.task_id}>
              <Button variant="link" className="h-auto min-w-0 justify-start whitespace-normal break-all text-left" onClick={() => onTaskChange(item.task_id)}>
                {item.metadata?.target_application || item.task_id}
              </Button>
              <span className="rounded-full bg-secondary px-2.5 py-1 text-xs font-medium text-secondary-foreground">
                {item.status}
              </span>
              <time className="text-sm text-muted-foreground">{new Date(item.created_at).toLocaleString()}</time>
            </div>
          ))}
          </div>
        </CardContent>
      </Card>
    </div>
  )
}
