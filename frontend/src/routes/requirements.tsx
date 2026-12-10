import {
  useEffect,
  useRef,
  useState,
  type SyntheticEvent,
} from 'react'
import {
  createFileRoute,
  Navigate,
} from '@tanstack/react-router'
import {
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import {
  ArrowLeft,
  ArrowRight,
  Check,
  Code2,
  FileArchive,
  FileText,
  Files,
  FolderOpen,
  Plus,
  RotateCcw,
} from 'lucide-react'

import { FileUpload } from '../components/file-upload'
import { SupportingEvidence } from '../components/supporting-evidence'
import { ConnectionSettings } from '../components/connection-settings'
import { DocumentDownload } from '../components/document-download'
import { Button } from '../components/ui/button'
import { Input } from '../components/ui/input'
import { Label } from '../components/ui/label'
import { Select } from '../components/ui/select'
import {
  ConfirmationDialog,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '../components/ui/dialog'
import { ErrorNotice } from '../components/ui/error-notice'
import { formatBytes } from '../lib/utils'
import {
  errorMessage,
  requirementsApi,
  type AnalysisOptions,
  type Requirement,
  type Uploads,
} from '../lib/requirements-api'

export const Route = createFileRoute('/requirements')({
  validateSearch: (
    search: Record<string, unknown>,
  ): { task?: string } => ({
    task:
      typeof search.task === 'string'
        ? search.task
        : undefined,
  }),
  component: RequirementsResultPage,
})

type WizardOptions = Omit<
  AnalysisOptions,
  | 'memory_project_id'
  | 'request_timeout_seconds'
  | 'top_p'
  | 'reasoning_effort'
  | 'verbosity'
>

const initialOptions: WizardOptions = {
  target_application: 'Not selected (choose during qTest upload)',
  defer_application: true,
  analysis_mode: 'INCREMENTAL',
  code_source: 'uploads',
  upload_kind: 'LOCAL_FILES',
  jira_issue_keys: [],
}

const inputSteps = [
  'Model and scope',
  'Source and supporting evidence',
  'Review and generate',
]

const wizardSteps = [
  ...inputSteps,
  'Upload to qTest',
]

const stepDescriptions = [
  'Choose the analysis scope and select a model.',
  'Add source code, supporting documents, or both. Include optional instructions if you have a specific focus.',
  'Check your inputs and settings before generating the report.',
]

function WizardProgress({
  step,
  onStepChange,
  onQtestStep,
}: {
  step: number
  onStepChange?: (step: number) => void
  onQtestStep?: () => void
}) {
  return (
    <nav
      aria-label="Requirements progress"
      className="rounded-xl border bg-card p-2"
    >
      <ol className="m-0 grid list-none grid-cols-4 gap-2 p-0 md:gap-3">
        {wizardSteps.map((label, index) => (
          <li key={label}>
            <button
              type="button"
              disabled={
                index === inputSteps.length
                  ? !onQtestStep
                  : !onStepChange || index > step
              }
              aria-label={
                index === inputSteps.length
                  ? `Step ${index + 1}: ${label}`
                  : label
              }
              onClick={() => {
                if (index === inputSteps.length) {
                  onQtestStep?.()
                } else {
                  onStepChange?.(index)
                }
              }}
              aria-current={
                step === index ? 'step' : undefined
              }
              className={`flex h-full w-full min-w-0 flex-col items-center gap-2 rounded-lg border px-2 py-3 text-center text-xs disabled:cursor-not-allowed md:flex-row md:gap-3 md:px-3 md:text-left md:text-sm ${
                step === index
                  ? 'border-primary bg-secondary font-semibold text-primary'
                  : 'border-transparent text-muted-foreground'
              }`}
            >
              <span
                className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full border ${
                  index <= step
                    ? 'border-primary bg-primary text-primary-foreground'
                    : 'bg-background opacity-60'
                }`}
                aria-hidden="true"
              >
                {index < step ? (
                  <Check className="h-4 w-4" />
                ) : (
                  index + 1
                )}
              </span>

              <span className="hidden min-w-0 md:inline">
                {label}
              </span>

              <span className="min-w-0 md:hidden">
                {
                  [
                    'Model',
                    'Evidence',
                    'Review',
                    'qTest',
                  ][index]
                }
              </span>
            </button>
          </li>
        ))}
      </ol>
    </nav>
  )
}

export function RequirementList({
  title,
  items,
}: {
  title: string
  items: Requirement[]
}) {
  return (
    <section className="space-y-3">
      <h3 className="text-lg font-semibold">
        {title}
      </h3>

      {items.length === 0 && (
        <p>
          Not evidenced in the supplied artifacts.
        </p>
      )}

      {items.map((item) => (
        <article
          className="space-y-2 rounded border p-4"
          key={item.id}
        >
          <h4 className="font-semibold">
            {item.id}: {item.requirement}
          </h4>

          <p>
            Acceptance criterion:{' '}
            {item.acceptanceCriterion ||
              'Not supplied'}
          </p>

          {item.childRequirements &&
            item.childRequirements.length > 0 && (
              <ul className="ml-5 list-disc">
                {item.childRequirements.map(
                  (child, index) => (
                    <li
                      key={`${child.name}-${index}`}
                    >
                      <strong>{child.name}:</strong>{' '}
                      {child.requirement}
                    </li>
                  ),
                )}
              </ul>
            )}

          <p className="text-sm">
            {item.evidenceStatus} /{' '}
            {item.implementationEvidenceStatus}
            {' / '}Priority:{' '}
            {item.priority ?? 'Not supplied'}
          </p>

          {item.validationNotes && (
            <p>{item.validationNotes}</p>
          )}
        </article>
      ))}
    </section>
  )
}

function RequirementsResultPage() {
  const { task: resultTaskId } =
    Route.useSearch()

  const navigate = Route.useNavigate()

  if (!resultTaskId) {
    return (
      <Navigate
        to="/repositories"
        search={{ task: undefined }}
        replace
      />
    )
  }

  return (
    <AnalysisResults
      taskId={resultTaskId}
      onNewAnalysis={() => {
        void navigate({
          to: '/repositories',
          search: { task: undefined },
        })
      }}
    />
  )
}

export function AnalysisResults({
  taskId,
  onNewAnalysis,
}: {
  taskId: string
  onNewAnalysis: () => void
}) {
  const queryClient = useQueryClient()

  const [
    qtestDestinationPending,
    setQtestDestinationPending,
  ] = useState(false)

  const [qtestTaskId, setQtestTaskId] =
    useState<string | null>(null)

  const resultHeading =
    useRef<HTMLHeadingElement>(null)

  const task = useQuery({
    queryKey: ['requirements-task', taskId],
    queryFn: async () =>
      (await requirementsApi.task(taskId)).data,
    refetchInterval: (query) =>
      ['pending', 'running'].includes(
        query.state.data?.status ?? '',
      )
        ? 1000
        : false,
  })

  const connections = useQuery({
    queryKey: ['connections'],
    queryFn: requirementsApi.connections,
    refetchInterval: 10000,
    enabled:
      task.data?.status === 'success',
  })

  const cancel = useMutation({
    mutationFn: () =>
      requirementsApi.cancel(taskId),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: [
          'requirements-task',
          taskId,
        ],
      }),
  })

  const running =
    task.data?.status === 'pending' ||
    task.data?.status === 'running'

  const result =
    task.data?.result?.analysis

  const canonical =
    task.data?.result?.canonical

  const qtestAvailable =
    !task.isError &&
    task.data?.status === 'success' &&
    Boolean(result)

  const qtestStep =
    qtestAvailable &&
    qtestTaskId === taskId

  const uploadProjectId = !connections.isError && connections.data?.qtest_connected
    ? connections.data.qtest_project_id : null
  const uploadApplications = useQuery({
    queryKey: ['qtest-upload-applications', uploadProjectId, connections.data?.qtest_connection_revision],
    queryFn: ({ signal }) => requirementsApi.qtestApplications(uploadProjectId!, signal),
    enabled: qtestStep && Boolean(uploadProjectId),
    retry: false,
    gcTime: 0,
  })

  const openQtestStep = qtestAvailable
    ? () => setQtestTaskId(taskId)
    : undefined

  useEffect(() => {
    if (qtestStep) {
      resultHeading.current?.focus()
    }
  }, [qtestStep])

  const requirementCount =
    canonical?.analysisSummary
      .totalRequirements ??
    (result
      ? [
          ...result.highLevelRequirements,
          ...result.nonFunctionalRequirements,
        ].reduce(
          (total, requirement) =>
            total +
            1 +
            (requirement
              .childRequirements?.length ?? 0),
          0,
        )
      : undefined)

  return (
    <div className="page-frame space-y-6">
      <header className="page-header">
        <div className="space-y-2">
          <h1
            ref={resultHeading}
            tabIndex={-1}
            className="page-title flex items-center gap-3 outline-none"
          >
            <FileText
              className="h-7 w-7 shrink-0 text-primary"
              aria-hidden="true"
            />

            {qtestStep
              ? 'Upload to qTest'
              : 'Analysis results'}
          </h1>

          {!qtestStep && (
            <p className="page-description">
              {canonical?.project.projectName ??
                task.data?.metadata
                  ?.target_application}
            </p>
          )}
        </div>

        <Button
          type="button"
          variant="outline"
          onClick={onNewAnalysis}
        >
          <Plus
            className="mr-2 h-4 w-4"
            aria-hidden="true"
          />
          New analysis
        </Button>
      </header>

      <WizardProgress
        step={
          qtestStep
            ? inputSteps.length
            : inputSteps.length - 1
        }
        onQtestStep={openQtestStep}
      />

      {qtestStep && (
        <p className="page-description">
          Step 4 of 4: optionally connect qTest and upload your reviewed requirements.
        </p>
      )}

      <p className="text-sm text-muted-foreground">
        The inputs for this run are locked. Use New
        analysis to generate requirements with
        different inputs.
      </p>

      {!qtestStep && task.isPending && (
        <p role="status">
          Loading analysis...
        </p>
      )}

      {!qtestStep && task.isError && (
        <div className="space-y-3">
          <ErrorNotice title="Results could not be loaded" details={errorMessage(task.error)}>
            <p>Retry the status check. This will not start another analysis.</p>
          </ErrorNotice>

          <Button
            type="button"
            variant="outline"
            onClick={() => {
              void task.refetch()
            }}
          >
            Retry status
          </Button>
        </div>
      )}

      {!qtestStep && task.data && (
        <section
          className="space-y-4 border-y py-6"
          aria-label="Analysis status"
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-xl font-semibold">
              Analysis status
            </h2>

            <span
              className="status-label"
              data-state={task.data.status}
            >
              {task.data.status}
            </span>
          </div>

          {task.data.message &&
            task.data.message.toLowerCase() !==
              task.data.status && (
              <p>{task.data.message}</p>
            )}

          <p className="text-sm font-medium">
            Analysis: {task.data.metadata?.target_application ?? 'Requirements analysis'}
          </p>
          <p className="break-all text-sm text-muted-foreground">
            Tracking reference: {task.data.task_id}
          </p>
          <p className="text-xs text-muted-foreground">
            Use this reference to find the analysis in Tasks or when contacting support.
          </p>

          {running && (
            <progress
              aria-label="Analysis progress"
              className="h-3 w-full accent-primary"
              max={100}
              value={task.data.progress}
            />
          )}

          {task.data.error && (
            <ErrorNotice title="Analysis could not finish" details={task.data.error}>
              <p>No report was published. Check the technical details, resolve the issue, then use New analysis to try again.</p>
            </ErrorNotice>
          )}

          {cancel.isError && (
            <ErrorNotice title="Cancellation could not be confirmed" details={errorMessage(cancel.error)}>
              <p>Check the latest task status before retrying; the analysis may still be running.</p>
            </ErrorNotice>
          )}

          {running && (
            <Button
              variant="outline"
              disabled={cancel.isPending}
              onClick={() => cancel.mutate()}
            >
              Cancel analysis
            </Button>
          )}

          {task.data.status === 'success' &&
            canonical && (
              <dl className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
                <div>
                  <dt className="text-muted-foreground">
                    Analysis mode
                  </dt>

                  <dd className="mt-1 text-lg font-semibold">
                    {
                      canonical.project
                        .analysisMode
                    }
                  </dd>
                </div>

                <div>
                  <dt className="text-muted-foreground">
                    Parent requirements
                  </dt>

                  <dd className="mt-1 text-lg font-semibold">
                    {
                      canonical.analysisSummary
                        .parentRequirements
                    }
                  </dd>
                </div>

                <div>
                  <dt className="text-muted-foreground">
                    Child requirements
                  </dt>

                  <dd className="mt-1 text-lg font-semibold">
                    {
                      canonical.analysisSummary
                        .childRequirements
                    }
                  </dd>
                </div>

                <div>
                  <dt className="text-muted-foreground">
                    Implementation verified
                  </dt>

                  <dd className="mt-1 text-lg font-semibold">
                    {
                      canonical.project
                        .implementationVerified
                    }
                  </dd>
                </div>
              </dl>
            )}

          {task.data.result
            ?.repository_coverage && (
            <p role="note">
              Analyzed{' '}
              {task.data.result.repository_coverage.retrievedCodeFiles.toLocaleString()}{' '}
              of{' '}
              {task.data.result.repository_coverage.indexedCodeFiles.toLocaleString()}{' '}
              eligible readable code files.
            </p>
          )}
        </section>
      )}

      {task.data?.status === 'success' &&
        result && (
          <DocumentDownload
            key={taskId}
            taskId={taskId}
            connectedProjectId={
              !connections.isError &&
              connections.data
                ?.qtest_connected
                ? connections.data
                    .qtest_project_id
                : null
            }
            connectedModuleId={
              !connections.isError
                ? connections.data
                    ?.qtest_module_id
                : null
            }
            requirementCount={
              requirementCount
            }
            qtestStep={qtestStep}
            onOpenQtestStep={
              openQtestStep
            }
            onCloseQtestStep={() =>
              setQtestTaskId(null)
            }
            destinationPending={
              qtestDestinationPending
            }
            connectionControls={
              <ConnectionSettings
                services={['qtest']}
                embedded
                qtestDestination={false}
                onQtestDestinationPendingChange={
                  setQtestDestinationPending
                }
              />
            }
            projectName={
              canonical?.project
                .projectName ?? task.data?.metadata?.target_application
            }
            applicationDeferred={task.data?.metadata?.application_deferred === true}
            applicationScope={`${uploadProjectId}:${connections.data?.qtest_connection_revision ?? ''}`}
            applications={uploadApplications.data?.project_id === uploadProjectId ? uploadApplications.data.applications : []}
            applicationsLoading={uploadApplications.isFetching}
            applicationsError={uploadApplications.isError ? errorMessage(uploadApplications.error) : undefined}
            onRefreshApplications={() => { void uploadApplications.refetch() }}
          />
        )}
    </div>
  )
}

export function RequirementsPanel({
  onTaskChange,
}: {
  onTaskChange: (taskId: string) => void
}) {
  const [step, setStep] = useState(0)
  const [confirmGeneration, setConfirmGeneration] = useState(false)
  const [sourceOpen, setSourceOpen] = useState(false)
  const [sourceSelections, setSourceSelections] = useState({
    uploads: true, repository: false, evidence: false, local: false,
  })

  const stepHeading =
    useRef<HTMLHeadingElement>(null)

  const [options, setOptions] =
    useState(initialOptions)
  const [temperatureInput, setTemperatureInput] = useState<string | null>(null)
  const [temperatureInputMessage, setTemperatureInputMessage] = useState('')

  const [uploads, setUploads] =
    useState<Uploads>({
      code_files: [],
      design_files: [],
      requirements_files: [],
      story_files: [],
    })

  const [
    fetchingEvidence,
    setFetchingEvidence,
  ] = useState(false)

  const [
    validationError,
    setValidationError,
  ] = useState('')

  useEffect(() => {
    stepHeading.current?.focus()
  }, [step])

  const connections = useQuery({
    queryKey: ['connections'],
    queryFn: requirementsApi.connections,
    refetchInterval: 10000,
  })

  const models = useQuery({
    queryKey: ['model-profiles'],
    queryFn:
      requirementsApi.modelProfiles,
  })

  const selectedModel =
    models.data?.find(
      (model) =>
        model.id === options.model,
    )

  const manualOverrides =
    options.allow_unverified_parameters ===
    true

  const temperatureEnabled = Boolean(
    selectedModel &&
      (selectedModel.supports_temperature ||
        manualOverrides),
  )

  const modelDefaults =
    selectedModel?.defaults

  const config = useQuery({
    queryKey: [
      'requirements-configuration',
    ],
    queryFn: async () =>
      (
        await requirementsApi.configuration()
      ).data,
  })

  const submit = useMutation({
    mutationFn: (payload: {
      options: AnalysisOptions
      uploads: Uploads
    }) =>
      requirementsApi.submit(
        payload.options,
        payload.uploads,
      ),
    onSuccess: ({ data }) => {
      onTaskChange(data.task_id)
    },
  })

  const activeUploads = {
    code_files: sourceSelections.uploads ? uploads.code_files : [],
    design_files: sourceSelections.evidence ? uploads.design_files : [],
    requirements_files: sourceSelections.evidence ? uploads.requirements_files : [],
    story_files: sourceSelections.evidence ? uploads.story_files : [],
  }
  const selectedFiles = Object.values(activeUploads).flat()

  const supportingEvidenceFileCount =
    activeUploads.design_files.length +
    activeUploads.requirements_files.length +
    activeUploads.story_files.length

  const selectedBytes =
    selectedFiles.reduce(
      (total, file) =>
        total + file.size,
      0,
    )

  const needsDiagramRenderer =
    sourceSelections.repository || sourceSelections.local ||
    activeUploads.code_files.length > 0

  const diagramRendererMissing =
    config.data
      ?.diagram_renderer_configured ===
    false

  const selectSource = (key: keyof typeof sourceSelections, checked: boolean) => {
    setSourceSelections((current) => ({
      ...current,
      ...(checked && key !== 'evidence'
        ? { uploads: false, repository: false, local: false }
        : {}),
      [key]: checked,
    }))
    if (checked) setSourceOpen(true)
  }

  function validateStep(
    currentStep: number,
  ): string {
    if (currentStep === 0) {
      if (temperatureInputMessage && (
        !temperatureInput || !selectedModel ||
        Number(temperatureInput) < selectedModel.temperature_min ||
        Number(temperatureInput) > selectedModel.temperature_max
      )) {
        return temperatureInputMessage
      }
      if (
        !connections.data
          ?.gateway_connected
      ) {
        return 'Verify and connect AI Gateway on the dashboard before analysis.'
      }

      if (!selectedModel) {
        return 'Select an administrator-configured model.'
      }

      if (
        temperatureInput !== null &&
        temperatureInput !== '' &&
        !/^-?(?:\d+(?:\.\d)?|\.\d)$/.test(temperatureInput)
      ) {
        return 'Temperature must be a whole number or have at most one decimal place.'
      }

      if (
        options.temperature !==
          undefined &&
        (!temperatureEnabled ||
          !Number.isFinite(
            options.temperature,
          ) ||
          options.temperature <
            selectedModel.temperature_min ||
          options.temperature >
            selectedModel.temperature_max)
      ) {
        return "Temperature is outside the selected model's configured range."
      }

      if (
        options.max_output_tokens !==
          undefined &&
        (!Number.isSafeInteger(
          options.max_output_tokens,
        ) ||
          options.max_output_tokens < 1 ||
          options.max_output_tokens >
            selectedModel.output_token_reserve)
      ) {
        return "Maximum output tokens must be a whole number within the selected model's output cap."
      }

      return ''
    }

    if (currentStep !== 1) {
      return ''
    }

    if ([sourceSelections.uploads, sourceSelections.repository, sourceSelections.local].filter(Boolean).length > 1) {
      return 'Choose only one code source for analysis: Upload code, Git, or Server directory.'
    }

    if (
      sourceSelections.repository && options.selected_path &&
      options.analysis_mode === 'FULL'
    ) {
      return 'Selected paths require INCREMENTAL or UNKNOWN scope.'
    }

    if (sourceSelections.repository) {
      try {
        const url = new URL(
          options.repo_url ?? '',
        )

        if (
          url.protocol !== 'https:' ||
          url.username ||
          url.password
        ) {
          return 'Provide an authorized HTTPS repository URL without credentials.'
        }
      } catch {
        return 'Provide an authorized HTTPS repository URL.'
      }
    }

    if (
      sourceSelections.local &&
      !options.local_path?.trim()
    ) {
      return 'Enter a server path inside the configured allowed root.'
    }

    const hasSourceCode =
      (sourceSelections.uploads && activeUploads.code_files.length > 0) ||
      (sourceSelections.repository && options.repo_url?.trim()) ||
      (sourceSelections.local && options.local_path?.trim())

    if (!hasSourceCode && !supportingEvidenceFileCount && !(sourceSelections.evidence && options.jira_issue_keys.length)) {
      return 'Provide source code, supporting evidence, or both.'
    }

    if (
      needsDiagramRenderer &&
      diagramRendererMissing
    ) {
      return (
        config.data
          ?.diagram_renderer_issue ??
        'Install Node.js 22.12+ and the Mermaid dependencies in frontend, then restart TIP.'
      )
    }

    if (config.data) {
      const files =
        Object.values(activeUploads).flat()

      const totalBytes = files.reduce(
        (total, file) =>
          total + file.size,
        0,
      )

      if (
        files.length >
          config.data.max_files ||
        totalBytes >
          config.data.max_upload_bytes
      ) {
        return `Select no more than ${config.data.max_files.toLocaleString()} ${
          config.data.max_files === 1
            ? 'file'
            : 'files'
        } and ${formatBytes(
          config.data.max_upload_bytes,
        )} combined across both sections.`
      }

      const supportingLimit =
        config.data
          .max_supporting_file_bytes

      if (
        supportingLimit !== undefined
      ) {
        const oversized = [
          ...activeUploads.design_files,
          ...activeUploads.requirements_files,
          ...activeUploads.story_files,
        ].find(
          (file) =>
            file.size >
            supportingLimit,
        )

        if (oversized) {
          return `${oversized.name} exceeds the ${formatBytes(
            supportingLimit,
          )} supporting-file limit.`
        }
      }
    }

    return ''
  }

  function onSubmit(
    event: SyntheticEvent,
    confirmed = false,
  ) {
    event.preventDefault()

    if (
      fetchingEvidence ||
      submit.isPending ||
      submit.isSuccess
    ) {
      return
    }

    setValidationError('')
    submit.reset()

    for (
      let currentStep = 0;
      currentStep <= step;
      currentStep += 1
    ) {
      const error =
        validateStep(currentStep)

      if (error) {
        setStep(currentStep)
        setValidationError(error)
        if (error.startsWith('Provide an authorized HTTPS repository URL')) {
          setSourceOpen(true)
        }
        return
      }
    }

    if (
      step <
      inputSteps.length - 1
    ) {
      setStep(step + 1)
      return
    }

    if (!confirmed) {
      setConfirmGeneration(true)
      return
    }

    submit.mutate({
      options: {
        ...options,
        code_source: sourceSelections.repository ? 'repository' : sourceSelections.local ? 'local' : 'uploads',
        selected_path: sourceSelections.repository ? options.selected_path : undefined,
        repo_url: sourceSelections.repository ? options.repo_url : undefined,
        branch: sourceSelections.repository ? options.branch : undefined,
        local_path: sourceSelections.local ? options.local_path : undefined,
        jira_issue_keys: sourceSelections.evidence ? options.jira_issue_keys : [],
      },
      uploads: activeUploads,
    })
  }

  return (
    <div className="page-frame space-y-4">
      <header className="page-header">
        <h1 className="page-title flex items-center gap-3">
          <FileText
            className="h-7 w-7 shrink-0 text-primary"
            aria-hidden="true"
          />
          Generate requirements
        </h1>
      </header>

      {config.isError && (
        <p role="alert">
          Backend configuration unavailable:{' '}
          {errorMessage(config.error)}
        </p>
      )}

      {config.data
        ?.analysis_prompts_configured ===
        false && (
        <p
          role="alert"
          className="rounded border border-amber-500 p-3"
        >
          {config.data
            .analysis_prompt_issue ??
            'The backend analysis prompt is missing or unreadable.'}
        </p>
      )}

      {diagramRendererMissing && (
        <p
          role="alert"
          className="rounded border border-amber-500 p-3"
        >
          Code-based analysis requires
          embedded UML images; TIP will
          not publish text-only UML
          reports.{' '}
          {config.data
            ?.diagram_renderer_issue ??
            'Install Node.js 22.12+ and the Mermaid dependencies in frontend, then restart TIP.'}
        </p>
      )}

      {config.data &&
        !config.data
          .gateway_configured && (
          <p
            role="alert"
            className="rounded border border-amber-500 p-3"
          >
            The backend AI gateway
            endpoint is not configured.
            Set TIP_GATEWAY_URL to the
            complete completion endpoint.
          </p>
        )}

      {config.data
        ?.gateway_configured &&
        !config.data
          .gateway_auth_configured && (
          <p
            role="alert"
            className="rounded border border-amber-500 p-3"
          >
            Verify and connect AI Gateway
            on the dashboard before
            analysis.
          </p>
        )}

      {config.data &&
        !config.data
          .persistence_configured && (
          <p
            role="alert"
            className="rounded border border-amber-500 p-3"
          >
            SQLite result storage is
            unavailable. Check that the
            backend data directory is
            writable.
          </p>
        )}

      <WizardProgress
        step={step}
        onStepChange={
          submit.isPending ||
          submit.isSuccess ||
          fetchingEvidence
            ? undefined
            : (nextStep) => {
                setStep(nextStep)
                setValidationError('')
              }
        }
      />

      <section
        aria-labelledby="requirements-step-heading"
        className={step === 1 && config.data ? 'grid items-start gap-4 lg:grid-cols-2 lg:gap-6' : 'space-y-1'}
      >
        <div className="min-w-0 space-y-1">
          <h2
            id="requirements-step-heading"
            ref={stepHeading}
            tabIndex={-1}
            className="text-xl font-semibold outline-none"
          >
            <span className="text-sm font-normal text-muted-foreground">
              Step {step + 1} of{' '}
              {wizardSteps.length}:{' '}
            </span>

            {wizardSteps[step]}
          </h2>

          <p className="text-sm text-muted-foreground">
            {stepDescriptions[step]}
          </p>
        </div>
        {step === 1 && config.data && (
          <section aria-label="Upload limits" className="min-w-0 space-y-2 rounded-lg border bg-secondary/40 p-4 text-xs">
            <p>
              Across both sections: maximum{' '}
              <strong>{config.data.max_files.toLocaleString()} uploaded {config.data.max_files === 1 ? 'file' : 'files'}</strong>
              {' '}and <strong>{formatBytes(config.data.max_upload_bytes)} combined</strong>.
            </p>
            <p className="text-muted-foreground">
              Selected: {selectedFiles.length.toLocaleString()} {selectedFiles.length === 1 ? 'file' : 'files'}, {formatBytes(selectedBytes)}.
              {' '}Selecting files does not start analysis.
            </p>
            {config.data.max_extracted_bytes !== undefined && (
              <p className="text-muted-foreground">
                Processing budget: {formatBytes(config.data.max_extracted_bytes)} total,
                including uploaded files and expanded source ZIP contents.
              </p>
            )}
          </section>
        )}
      </section>

      <form
        onSubmit={onSubmit}
        noValidate
        aria-describedby={
          validationError
            ? 'wizard-error'
            : undefined
        }
      >
        <fieldset
          disabled={
            submit.isPending ||
            submit.isSuccess ||
            fetchingEvidence
          }
          className="min-w-0 space-y-6 disabled:opacity-70"
        >
          <section
            hidden={step !== 0}
            className="workflow-panel min-w-0 space-y-3"
            aria-label="Model and scope controls"
          >
            {models.isError && (
              <ErrorNotice title="Model profiles unavailable" details={errorMessage(models.error)}>
                <p>Check the backend connection, then reload the model list.</p>
                <Button type="button" variant="outline" disabled={models.isFetching} onClick={() => { void models.refetch() }}>Retry models</Button>
              </ErrorNotice>
            )}

            {connections.isError && (
              <ErrorNotice title="Connection status unavailable" details={errorMessage(connections.error)}>
                <p>Return to the dashboard to check the AI Gateway connection before continuing.</p>
              </ErrorNotice>
            )}

            <div className="space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="analysis-model">
                  Model
                </Label>

                <Select
                  id="analysis-model"
                  value={
                    options.model ?? ''
                  }
                  onChange={(event) => {
                    setTemperatureInput(null)
                    setTemperatureInputMessage('')
                    setOptions({
                      ...options,
                      model:
                        event.target.value ||
                        undefined,
                      temperature: undefined,
                      max_output_tokens:
                        undefined,
                      allow_unverified_parameters:
                        undefined,
                    })
                  }}
                >
                  <option value="">
                    Select a model
                  </option>

                  {models.data?.map(
                    (model) => (
                      <option
                        key={model.id}
                        value={model.id}
                      >
                        {model.id}
                      </option>
                    ),
                  )}
                </Select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="analysis-mode">Scope</Label>
                <Select
                  id="analysis-mode"
                  value={options.analysis_mode}
                  onChange={(event) => setOptions({
                    ...options,
                    analysis_mode: event.target.value as AnalysisOptions['analysis_mode'],
                  })}
                >
                  <option value="INCREMENTAL">Incremental: selected artifacts</option>
                  <option value="FULL">Full: complete supplied scope</option>
                  <option value="UNKNOWN">Unknown completeness</option>
                </Select>
              </div>
              </div>

              {models.data?.length === 0 && (
                <p role="alert">
                  No administrator-configured
                  models are available.
                </p>
              )}

              {selectedModel && (
                <dl className="grid grid-cols-3 gap-3 border-y py-3 text-sm tabular-nums">
                  <div>
                    <dt className="text-xs text-muted-foreground">
                      Input budget
                    </dt>

                    <dd className="mt-1 font-semibold">
                      {selectedModel.input_token_budget.toLocaleString()}
                    </dd>
                  </div>

                  <div>
                    <dt className="text-xs text-muted-foreground">
                      Output reserve
                    </dt>

                    <dd className="mt-1 font-semibold">
                      {selectedModel.output_token_reserve.toLocaleString()}
                    </dd>
                  </div>

                  <div>
                    <dt className="text-xs text-muted-foreground">
                      Context limit
                    </dt>

                    <dd className="mt-1 font-semibold">
                      {selectedModel.context_token_limit.toLocaleString()}
                    </dd>
                  </div>
                </dl>
              )}

              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                  <Label htmlFor="temperature">
                    Temperature
                  </Label>

                  <Input
                    id="temperature"
                    type="number"
                    step="any"
                    min={
                      selectedModel
                        ?.temperature_min
                    }
                    max={
                      selectedModel
                        ?.temperature_max
                    }
                    disabled={
                      !selectedModel ||
                      !temperatureEnabled
                    }
                    aria-describedby={temperatureInputMessage ? 'temperature-capability temperature-input-message' : 'temperature-capability'}
                    aria-invalid={Boolean(temperatureInputMessage) && (
                      !temperatureInput || !selectedModel ||
                      Number(temperatureInput) < selectedModel.temperature_min ||
                      Number(temperatureInput) > selectedModel.temperature_max
                    )}
                    value={
                      temperatureInput ??
                      ''
                    }
                    placeholder={modelDefaults?.temperature === undefined
                      ? 'Gateway default' : `Default: ${modelDefaults.temperature}`}
                    onChange={(event) => {
                      const value = event.target.value
                      if (value !== '' && !/^-?(?:\d+(?:\.\d)?|\.\d)$/.test(value)) {
                        setTemperatureInputMessage('Temperature must have at most one decimal place. Extra input was not accepted.')
                        return
                      }
                      if (value !== '' && selectedModel) {
                        const numericValue = Number(value)
                        const { temperature_min: min, temperature_max: max } = selectedModel
                        const rangeMessage = `Temperature must be between ${min} and ${max}.`
                        if (numericValue > max || numericValue < min) {
                          const first = Math.ceil(min * 10)
                          const last = Math.floor(max * 10)
                          const validPrefix = numericValue >= 0 && !value.includes('.') &&
                            Array.from({ length: Math.max(0, last - first + 1) }, (_, index) => (first + index) / 10).some(
                              (candidate) => candidate >= min && candidate <= max &&
                                candidate.toFixed(1).startsWith(value),
                            )
                          setTemperatureInputMessage(validPrefix ? rangeMessage : `${rangeMessage} Entry not accepted.`)
                          if (!validPrefix) return
                        } else {
                          setTemperatureInputMessage('')
                        }
                      } else {
                        setTemperatureInputMessage('')
                      }
                      setTemperatureInput(value)
                      setOptions({
                        ...options,
                        temperature:
                          value === ''
                            ? undefined
                            : event.target
                                .valueAsNumber,
                      })
                    }}
                  />

                  <p
                    id="temperature-capability"
                    className="text-xs text-muted-foreground"
                  >
                    {!selectedModel
                      ? 'Select a model to configure temperature.'
                      : temperatureEnabled
                        ? `Use at most one decimal place. Range: ${selectedModel.temperature_min} to ${selectedModel.temperature_max}. Default: ${
                            modelDefaults?.temperature ??
                            'Gateway default'
                          }.`
                        : 'This model profile does not expose temperature. Enable Manually edit temperature below to enter a value.'}
                  </p>
                  {temperatureInputMessage && (
                    <p id="temperature-input-message" role="status" className="text-xs text-destructive">
                      {temperatureInputMessage}
                    </p>
                  )}
                </div>

                <div className="space-y-2">
                  <Label htmlFor="max-output-tokens">
                    Maximum output tokens
                  </Label>

                  <Input
                    id="max-output-tokens"
                    type="number"
                    step="1"
                    min="1"
                    max={
                      selectedModel
                        ?.output_token_reserve
                    }
                    disabled={
                      !selectedModel
                    }
                    value={
                      options.max_output_tokens ??
                      modelDefaults
                        ?.max_output_tokens ??
                      selectedModel
                        ?.output_token_reserve ??
                      ''
                    }
                    placeholder={
                      selectedModel
                        ? `Default: ${selectedModel.output_token_reserve.toLocaleString()}`
                        : 'Select a model'
                    }
                    onChange={(event) =>
                      setOptions({
                        ...options,
                        max_output_tokens:
                          event.target
                            .value === ''
                            ? undefined
                            : event.target
                                .valueAsNumber,
                      })
                    }
                  />

                  {selectedModel && (
                    <p className="text-xs text-muted-foreground">
                      Enter a whole number
                      between 1 and{' '}
                      {selectedModel.output_token_reserve.toLocaleString()}
                      .
                    </p>
                  )}
                </div>
              </div>

              <div className="rounded-lg border p-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <label className="flex items-center gap-2 text-sm font-medium">
                    <input
                      type="checkbox"
                      className="h-4 w-4 shrink-0"
                      disabled={
                        !selectedModel
                      }
                      checked={
                        manualOverrides
                      }
                      aria-describedby="manual-parameters-status"
                      onChange={(event) => {
                        if (!event.target.checked && !selectedModel?.supports_temperature) {
                          setTemperatureInput(null)
                          setTemperatureInputMessage('')
                        }
                        setOptions({
                          ...options,
                          allow_unverified_parameters:
                            event.target
                              .checked ||
                            undefined,
                          temperature:
                            event.target
                              .checked ||
                            selectedModel
                              ?.supports_temperature
                              ? options.temperature
                              : undefined,
                        })
                      }}
                    />

                    Manually edit
                    temperature
                  </label>

                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    disabled={
                      !selectedModel
                    }
                    title="Reset model settings"
                    aria-label="Reset model settings"
                    onClick={() => {
                      setTemperatureInput(null)
                      setTemperatureInputMessage('')
                      setOptions({
                        ...options,
                        temperature:
                          undefined,
                        max_output_tokens:
                          undefined,
                        allow_unverified_parameters:
                          undefined,
                      })

                      setValidationError('')
                    }}
                  >
                    <RotateCcw
                      className="h-4 w-4"
                      aria-hidden="true"
                    />
                  </Button>
                </div>

                <p
                  id="manual-parameters-status"
                  className="mt-1 text-xs text-muted-foreground"
                >
                  Use only if your gateway supports temperature for this model.
                </p>
              </div>

              {selectedModel && (
                <div
                  role="note"
                  className="rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950"
                >
                  <p className="font-semibold">
                    Verify parameter values before continuing
                  </p>

                  <p className="mt-1">
                    Confirm temperature and output tokens are supported by your model and gateway.
                  </p>

                  {manualOverrides && (
                    <p className="mt-1 font-medium">
                      Manual temperature support is unverified.
                    </p>
                  )}
                </div>
              )}
            </div>
          </section>

          <div
            hidden={step !== 1}
            className="min-w-0 space-y-6"
          >
            <section
              aria-label="Source"
              className="workflow-panel space-y-5"
            >
              <h3 className="text-lg font-semibold">Source</h3>
              <fieldset className="space-y-2">
                <legend className="text-sm font-semibold">Select source</legend>
                {([
                  { key: 'uploads', label: 'Upload code' },
                  { key: 'repository', label: 'Git' },
                  { key: 'evidence', label: 'Supporting evidence' },
                ] as const).map(({ key, label }) => (
                  <label key={key} className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={sourceSelections[key]}
                      onChange={(event) => selectSource(key, event.target.checked)} />
                    {label}
                  </label>
                ))}
              </fieldset>
              {config.data?.server_directories_enabled && (
                <fieldset className="space-y-2">
                  <legend className="text-sm font-semibold">Additional source</legend>
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={sourceSelections.local}
                      onChange={(event) => selectSource('local', event.target.checked)} />
                    Server directory
                  </label>
                </fieldset>
              )}
              <p className="text-xs text-muted-foreground">Choose one code source, supporting evidence, or both. Switching code sources retains your selections.</p>
              <Button type="button" variant="outline" onClick={() => setSourceOpen(true)}>Configure selected sources</Button>
              <Dialog open={sourceOpen} onOpenChange={setSourceOpen}>
                <DialogContent className="flex max-h-[90dvh] max-w-[96rem] flex-col overflow-hidden p-0">
                  <DialogHeader className="mb-0 shrink-0 px-6 pb-4 pt-6">
                    <DialogTitle>Configure sources</DialogTitle>
                    <DialogDescription>Enter details for the selected sources.</DialogDescription>
                  </DialogHeader>
                  <div className={`grid min-h-0 min-w-0 flex-1 auto-rows-max items-stretch gap-4 overflow-y-auto px-6 pb-4 ${
                    sourceSelections.evidence && (sourceSelections.uploads || sourceSelections.repository || sourceSelections.local)
                      ? 'grid-cols-1 lg:grid-cols-2' : 'grid-cols-1'
                  }`}>
                {(sourceSelections.uploads || sourceSelections.repository || sourceSelections.local) && (
                <section
                  aria-label="Source inputs"
                  className="flex min-w-0 flex-col overflow-hidden rounded-lg border border-secondary bg-white"
                >
                  <div className="border-b border-secondary p-4 bg-gray-50">
                    <h4 className="text-sm font-semibold text-foreground">
                      Source
                    </h4>
                  </div>
                  <div className="flex-1 p-4">
                    <div className="space-y-3">
                      {sourceSelections.uploads && (
                        <div className="space-y-3 border-t border-border pt-3">
                          <div className="text-xs font-semibold text-foreground/80">Upload type</div>
                          <div className="flex flex-col gap-2" role="group" aria-label="Upload type">
                            {([
                              { value: 'LOCAL_FILES', label: 'Files', icon: Files },
                              { value: 'LOCAL_FOLDER', label: 'Folder', icon: FolderOpen },
                              { value: 'ARCHIVE', label: 'ZIP', icon: FileArchive },
                            ] as const).map(({ value, label, icon: Icon }) => (
                              <Button
                                key={value}
                                type="button"
                                variant="outline"
                                size="sm"
                                aria-pressed={options.upload_kind === value}
                                className={`h-8 justify-start gap-2 px-3 text-sm transition-colors ${
                                  options.upload_kind === value
                                    ? 'border-primary bg-primary text-primary-foreground hover:bg-primary/90'
                                    : 'border-input hover:bg-secondary/50'
                                }`}
                                onClick={() => {
                                  if (options.upload_kind !== value) {
                                    setOptions({ ...options, upload_kind: value })
                                    setUploads({ ...uploads, code_files: [] })
                                  }
                                }}
                              >
                                <Icon className="h-4 w-4" aria-hidden="true" />
                                {label}
                              </Button>
                            ))}
                          </div>

                          <div className="space-y-2">
                            <div className="text-xs font-semibold text-foreground/80">Files</div>
                            <FileUpload
                              key={options.upload_kind}
                              id="code-files"
                              ribbonMode={false}
                              title={
                                options.upload_kind === 'LOCAL_FOLDER'
                                  ? 'Code folder'
                                  : options.upload_kind === 'ARCHIVE'
                                    ? 'Code archive'
                                    : 'Code files'
                              }
                              action="Upload"
                              icon={
                                options.upload_kind === 'LOCAL_FOLDER'
                                  ? FolderOpen
                                  : options.upload_kind === 'ARCHIVE'
                                    ? FileArchive
                                    : Code2
                              }
                              accept={options.upload_kind === 'ARCHIVE' ? '.zip' : undefined}
                              folder={options.upload_kind === 'LOCAL_FOLDER'}
                              files={uploads.code_files}
                              onChange={(files) => {
                                setUploads((current) => ({
                                  ...current,
                                  code_files: files,
                                }))
                              }}
                            />
                          </div>

                          {options.upload_kind === 'ARCHIVE' && config.data && (
                            <div className="text-xs text-muted-foreground space-y-1">
                              {config.data.max_archive_files !== undefined && (
                                <p>Max {config.data.max_archive_files.toLocaleString()} files</p>
                              )}
                              {config.data.max_archive_entries !== undefined && (
                                <p>Max {config.data.max_archive_entries.toLocaleString()} entries per ZIP</p>
                              )}
                            </div>
                          )}
                        </div>
                      )}

                      {sourceSelections.repository && (
                        <div className="space-y-3 border-t border-border pt-3">
                          <div className="space-y-2">
                            <Label htmlFor="repo-url" className="text-xs font-semibold text-foreground/80">Repository URL (required)</Label>
                            <Input
                              id="repo-url"
                              type="url"
                              placeholder="https://github.com/owner/repository.git"
                              aria-required="true"
                              aria-invalid={validationError.startsWith('Provide an authorized HTTPS repository URL') || undefined}
                              aria-describedby={validationError.startsWith('Provide an authorized HTTPS repository URL') ? 'repo-url-error' : undefined}
                              value={options.repo_url ?? ''}
                              className="h-9 text-sm border border-input rounded-md bg-background px-3 py-2 text-foreground placeholder:text-muted-foreground hover:border-primary/50 focus:border-primary focus:ring-2 focus:ring-primary/20"
                              onChange={(event) => {
                                setOptions({ ...options, repo_url: event.target.value })
                                if (validationError.startsWith('Provide an authorized HTTPS repository URL')) {
                                  setValidationError('')
                                }
                              }}
                            />
                            {validationError.startsWith('Provide an authorized HTTPS repository URL') && (
                              <p id="repo-url-error" role="alert" className="text-sm text-destructive">
                                {validationError}
                              </p>
                            )}
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="repo-branch" className="text-xs font-semibold text-foreground/80">Branch (optional)</Label>
                            <Input
                              id="repo-branch"
                              value={options.branch ?? ''}
                              className="h-9 text-sm border border-input rounded-md bg-background px-3 py-2 text-foreground placeholder:text-muted-foreground hover:border-primary/50 focus:border-primary focus:ring-2 focus:ring-primary/20"
                              onChange={(event) =>
                                setOptions({ ...options, branch: event.target.value || undefined })
                              }
                            />
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="repo-path" className="text-xs font-semibold text-foreground/80">Path (optional)</Label>
                            <Input
                              id="repo-path"
                              placeholder="e.g. src/app"
                              value={options.selected_path ?? ''}
                              className="h-9 text-sm border border-input rounded-md bg-background px-3 py-2 text-foreground placeholder:text-muted-foreground hover:border-primary/50 focus:border-primary focus:ring-2 focus:ring-primary/20"
                              onChange={(event) =>
                                setOptions({ ...options, selected_path: event.target.value || undefined })
                              }
                            />
                          </div>
                        </div>
                      )}

                      {sourceSelections.local && (
                        <div className="space-y-2 border-t border-border pt-3">
                          <Label htmlFor="server-path" className="text-xs font-semibold text-foreground/80">Server directory path</Label>
                          <Input
                            id="server-path"
                            value={options.local_path ?? ''}
                            className="h-9 text-sm border border-input rounded-md bg-background px-3 py-2 text-foreground placeholder:text-muted-foreground hover:border-primary/50 focus:border-primary focus:ring-2 focus:ring-primary/20"
                            onChange={(event) =>
                              setOptions({ ...options, local_path: event.target.value || undefined })
                            }
                          />
                        </div>
                      )}
                    </div>
                  </div>
                </section>
                )}
                {sourceSelections.evidence && (
                  <section
                    aria-label="Supporting evidence"
                    className="flex min-w-0 flex-col overflow-hidden rounded-lg border border-primary/20 bg-white"
                  >
                    <div className="border-b border-primary/10 bg-primary/5 p-4">
                      <h4 className="text-sm font-semibold text-foreground">
                        Supporting evidence
                      </h4>
                    </div>
                    <div className="space-y-4 p-4">
                      <p className="text-sm leading-6 text-muted-foreground">
                        Add design documents, requirements, or Jira stories.
                      </p>
                      {supportingEvidenceFileCount > 0 && (
                        <p className="text-xs text-muted-foreground">
                          {supportingEvidenceFileCount} supporting{' '}
                          {supportingEvidenceFileCount === 1 ? 'file' : 'files'}{' '}
                          added.
                        </p>
                      )}
                      <SupportingEvidence
                        uploads={uploads}
                        onChange={setUploads}
                        onBusyChange={setFetchingEvidence}
                        maxFileBytes={config.data?.max_supporting_file_bytes}
                      />
                    </div>
                  </section>
                )}
                  </div>
                  <div className="flex shrink-0 justify-end border-t px-6 py-4">
                    <Button type="button" onClick={() => setSourceOpen(false)}>Done</Button>
                  </div>
                </DialogContent>
              </Dialog>
                  <section
                    aria-label="Additional instructions"
                    className="workflow-panel space-y-4"
                  >
                    <h3 className="text-lg font-semibold">
                      Additional instructions
                    </h3>

                    <div className="space-y-3">
                      <div className="space-y-1">
                        <Label htmlFor="analysis-focus">
                          What should TIP focus on?
                        </Label>
                        <p id="analysis-focus-help" className="text-xs text-muted-foreground">
                          Add any extra context or priorities for this analysis. Leave blank to use TIP's standard prompt.
                        </p>
                      </div>
                      <textarea
                        id="analysis-focus"
                        maxLength={2000}
                        rows={3}
                        aria-describedby="analysis-focus-help analysis-focus-count"
                        placeholder="Example: Prioritize payment validation and error handling."
                        className="w-full resize-y rounded-md border border-input bg-background p-3 text-sm"
                        value={options.focus ?? ''}
                        onChange={(event) =>
                          setOptions({
                            ...options,
                            focus: event.target.value || undefined,
                          })
                        }
                      />

                      <div className="flex justify-end text-xs text-muted-foreground">
                        <p id="analysis-focus-count">
                          {(options.focus ?? '').length} / 2,000 characters
                        </p>
                      </div>
                    </div>
                  </section>
            </section>
          </div>

          <section
            hidden={step !== 2}
            className="workflow-panel space-y-5"
          >
            <dl className="grid gap-x-6 gap-y-4 text-sm sm:grid-cols-2 [&_dd]:mt-1 [&_dd]:font-medium">
              <div>
                <dt className="text-sm text-muted-foreground">
                  Scope
                </dt>

                <dd>
                  {options.analysis_mode}
                </dd>
              </div>

              <div>
                <dt className="text-sm text-muted-foreground">
                  Source
                </dt>

                <dd className="break-all">
                  {sourceSelections.repository ? options.repo_url :
                    sourceSelections.local ? options.local_path :
                    activeUploads.code_files.length ? options.upload_kind : 'Supporting evidence only'}
                </dd>
              </div>

              <div>
                <dt className="text-sm text-muted-foreground">
                  Selected subdirectory
                </dt>

                <dd className="break-all">
                  {(sourceSelections.repository && options.selected_path) ||
                    'Not supplied'}
                </dd>
              </div>

              <div>
                <dt className="text-sm text-muted-foreground">
                  Branch
                </dt>

                <dd>
                  {(sourceSelections.repository && options.branch) ||
                    'Default'}
                </dd>
              </div>

              <div>
                <dt className="text-sm text-muted-foreground">
                  Model
                </dt>

                <dd className="break-all">
                  {options.model}
                </dd>
              </div>

              <div>
                <dt className="text-sm text-muted-foreground">
                  Parameter validation
                </dt>

                <dd>
                  {manualOverrides
                    ? 'Manual temperature override; gateway support unverified'
                    : 'Configured model capabilities'}
                </dd>
              </div>

              <div>
                <dt className="text-sm text-muted-foreground">
                  Temperature
                </dt>

                <dd>
                  {temperatureEnabled
                    ? options.temperature ??
                      modelDefaults
                        ?.temperature ??
                      'Gateway default'
                    : 'Not enabled; omitted'}
                </dd>
              </div>

              <div>
                <dt className="text-sm text-muted-foreground">
                  Maximum output tokens
                </dt>

                <dd>
                  {(
                    options.max_output_tokens ??
                    modelDefaults
                      ?.max_output_tokens ??
                    selectedModel
                      ?.output_token_reserve
                  )?.toLocaleString()}
                </dd>
              </div>

              <div>
                <dt className="text-sm text-muted-foreground">
                  Additional guidance
                </dt>

                <dd className="whitespace-pre-wrap break-words">
                  {options.focus ||
                    'No additional guidance; the default prompt applies.'}
                </dd>
              </div>
            </dl>

            <div className="grid gap-4 sm:grid-cols-2">
              {Object.entries(
                activeUploads,
              ).map(
                ([group, files]) => (
                  <div
                    key={group}
                    className="min-w-0"
                  >
                    <h3 className="font-semibold">
                      {
                        {
                          code_files:
                            'Source',
                          design_files:
                            'Design documents',
                          requirements_files:
                            'Existing requirements',
                          story_files:
                            'Jira stories',
                        }[group]
                      }{' '}
                      ({files.length})
                    </h3>

                    <ul className="max-h-36 overflow-auto text-sm">
                      {files.map(
                        (
                          file: File,
                          index: number,
                        ) => (
                          <li
                            className="break-all"
                            key={`${file.name}-${index}`}
                          >
                            {file.webkitRelativePath ||
                              file.name}
                          </li>
                        ),
                      )}
                    </ul>
                  </div>
                ),
              )}
            </div>

            <p
              className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs text-amber-950"
              role="note"
            >
              Inputs lock after submission. Results remain in Tasks; qTest
              upload is optional.
            </p>
          </section>

          <div
            className="wizard-actions lg:col-span-2"
            data-step={step}
          >
            {step > 0 && (
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setStep(step - 1)
                  setValidationError('')
                }}
              >
                <ArrowLeft
                  className="mr-2 h-4 w-4"
                  aria-hidden="true"
                />
                Back
              </Button>
            )}

            {step <
            inputSteps.length - 1 ? (
              <Button type="submit">
                Continue

                <ArrowRight
                  className="ml-2 h-4 w-4"
                  aria-hidden="true"
                />
              </Button>
            ) : (
              <Button
                type="submit"
                className="shadow-sm"
                disabled={
                  !config.data
                    ?.gateway_configured ||
                  !config.data
                    ?.gateway_auth_configured ||
                  !connections.data
                    ?.gateway_connected ||
                  !selectedModel ||
                  !config.data
                    ?.persistence_configured ||
                  config.data
                    ?.analysis_prompts_configured ===
                    false ||
                  (needsDiagramRenderer &&
                    diagramRendererMissing)
                }
              >
                {submit.isPending
                  ? 'Uploading...'
                  : 'Generate requirements'}
              </Button>
            )}
          </div>
        </fieldset>
      </form>

      <ConfirmationDialog
        open={confirmGeneration}
        onOpenChange={setConfirmGeneration}
        title="Generate requirements?"
        description="The inputs for this run will be locked and you cannot revisit steps 1-3. After generation, you can optionally upload to qTest in step 4, reopen results from Tasks, or start a new analysis."
        descriptionClassName="text-xs"
        confirmLabel="Generate requirements"
        onConfirm={(event) => onSubmit(event, true)}
      />

      {(validationError ||
        submit.isError) && (
        <ErrorNotice
          id="wizard-error"
          title={validationError ? 'Check your inputs' : 'Analysis could not start'}
          details={validationError ? undefined : errorMessage(submit.error)}
        >
          <p>{validationError || 'Your inputs are still editable. Check the details and your connection before trying again.'}</p>
        </ErrorNotice>
      )}
    </div>
  )
}
