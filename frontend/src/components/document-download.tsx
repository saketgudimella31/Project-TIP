import {
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { isAxiosError } from 'axios'
import {
  Archive,
  ArrowLeft,
  ArrowRight,
  Braces,
  CircleAlert,
  CircleCheck,
  FileInput,
  FileText,
  Upload,
} from 'lucide-react'

import { Button } from './ui/button'
import {
  errorMessage,
  requirementsApi,
  type QTestUploadResult,
} from '../lib/requirements-api'

type DocumentDownloadProps = {
  taskId: string
  projectName?: string
  applicationDeferred?: boolean
  connectedProjectId?: number | null
  connectedModuleId?: number | null
  requirementCount?: number
  connectionControls?: ReactNode
  destinationPending?: boolean
  qtestStep?: boolean
  onOpenQtestStep?: () => void
  onCloseQtestStep?: () => void
  applicationScope?: string
  applications?: { label: string; value: string | null }[]
  applicationsLoading?: boolean
  applicationsError?: string
  onRefreshApplications?: () => void
}

type ApiImportState = {
  scope: string
  result?: QTestUploadResult
  error?: string
}

export function DocumentDownload({
  taskId,
  projectName,
  applicationDeferred = false,
  connectedProjectId,
  requirementCount,
  connectionControls,
  destinationPending = false,
  qtestStep = false,
  onOpenQtestStep,
  onCloseQtestStep,
  applicationScope,
  applications = [],
  applicationsLoading = false,
  applicationsError,
  onRefreshApplications,
}: DocumentDownloadProps) {
  const [reviewedReport, setReviewedReport] = useState<
    string | null
  >(null)

  const [uploadingApi, setUploadingApi] =
    useState(false)

  const [apiImport, setApiImport] =
    useState<ApiImportState | null>(null)

  const [applicationChoice, setApplicationChoice] = useState<{ scope: string; label: string } | null>(null)
  const selectionScope = applicationScope ?? String(connectedProjectId ?? '')
  const application = applicationChoice?.scope === selectionScope &&
    applications.some((item) => item.label === applicationChoice.label && item.value !== null)
    ? applicationChoice.label : ''

  const reviewKey = JSON.stringify([
    taskId,
    connectedProjectId ?? null,
    projectName ?? null,
    selectionScope,
    application,
  ])

  const reviewed = reviewedReport === reviewKey

  const operationInFlight = useRef(false)

  const currentApiImport =
    apiImport?.scope === reviewKey ? apiImport : null

  const currentReviewKey = useRef(reviewKey)

  useLayoutEffect(() => {
    currentReviewKey.current = reviewKey
  }, [reviewKey])

  const uploadViaApi = async () => {
    if (
      operationInFlight.current ||
      destinationPending ||
      !reviewed ||
      !application ||
      applicationsLoading ||
      Boolean(applicationsError) ||
      currentApiImport?.result?.success
    ) {
      return
    }

    const projectId = connectedProjectId

    if (
      !projectId ||
      !Number.isSafeInteger(projectId) ||
      projectId <= 0
    ) {
      setApiImport({
        scope: reviewKey,
        error:
          'Connect qTest before uploading requirements.',
      })

      return
    }

    if (requirementCount === 0) {
      setApiImport({
        scope: reviewKey,
        error:
          'This report has no requirements to import.',
      })

      return
    }

    operationInFlight.current = true
    setUploadingApi(true)
    setApiImport({
      scope: reviewKey,
    })

    try {
      const result =
        await requirementsApi.uploadQtest(
          taskId,
          projectId,
          null,
          undefined,
          false,
          false,
          true,
          true,
          application,
        )

      if (currentReviewKey.current === reviewKey) {
        setApiImport({
          scope: reviewKey,
          result,
        })
      }
    } catch (error: unknown) {
      if (currentReviewKey.current === reviewKey) {
        setApiImport({
          scope: reviewKey,
          error: isAxiosError(error) && !error.response
            ? `${errorMessage(error)} Check qTest before retrying an interrupted request; some records may already exist.`
            : errorMessage(error),
        })
      }
    } finally {
      operationInFlight.current = false
      setUploadingApi(false)
    }
  }

  const uploadedRecords = currentApiImport?.result
    ? [
        ...currentApiImport.result.created,
        ...currentApiImport.result.already_uploaded,
      ]
    : []

  const visibleWarnings =
    currentApiImport?.result?.warnings
      ?.filter(
        (warning) =>
          !warning.startsWith(
            'Unmapped or read-only TIP metadata was omitted from qTest and remains in the workbook:',
          ),
      )
      .filter(
        (warning) =>
          !currentApiImport.result?.success ||
          !(
            warning.startsWith(
              'Field settings were denied (HTTP 403).',
            ) ||
            warning.startsWith(
              'Priority was unspecified for ',
            )
          ),
      ) ?? []

  /*
   * Step 4 renders only the qTest connection and review
   * interface. It does not render analysis status,
   * generated-document cards, or the qTest yes/no question.
   */
  if (qtestStep) {
    return (
      <section
        className="w-full space-y-5"
        aria-label="Upload generated requirements to qTest"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">
            Review your generated report, then connect and upload when ready.
          </p>

          {onCloseQtestStep && (
            <Button
              type="button"
              variant="outline"
              onClick={onCloseQtestStep}
              disabled={uploadingApi}
            >
              <ArrowLeft
                className="mr-2 h-4 w-4"
                aria-hidden="true"
              />

              Back to generated files
            </Button>
          )}
        </div>

        <div className="workflow-panel space-y-5">
          {connectionControls && (
            <fieldset
              disabled={uploadingApi}
              aria-label="qTest connection settings"
              className="min-w-0 space-y-4 border-b pb-5"
            >
              <h3 className="text-lg font-semibold">
                Connection
              </h3>

              {connectionControls}
            </fieldset>
          )}

          <section
            aria-label="Report review"
            className="min-w-0 space-y-4"
          >
            <h3 className="text-lg font-semibold">
              Report review
            </h3>

            {connectedProjectId ? (
              <dl className="grid grid-cols-2 gap-4 rounded-lg bg-secondary/60 p-4 text-sm">
                <div className="space-y-1">
                  <dt className="text-muted-foreground">
                    Project
                  </dt>

                  <dd className="font-semibold tabular-nums">
                    {connectedProjectId}
                  </dd>
                </div>

                {requirementCount !== undefined && <div className="space-y-1">
                  <dt className="text-muted-foreground">Requirements</dt>
                  <dd className="font-semibold tabular-nums">{requirementCount.toLocaleString()}</dd>
                </div>}

                <div className="col-span-2 min-w-0 space-y-1">
                  <dt className="text-muted-foreground">
                    Destination
                  </dt>

                  <dd className="break-words font-semibold">
                    {currentApiImport?.result?.destination?.module_name
                      ?? (applicationDeferred ? application || null : projectName)
                      ?? (applicationDeferred ? 'Select an application' : "Named after this report's Target application")}
                  </dd>
                  <dd className="text-xs text-muted-foreground">
                    {applicationDeferred
                      ? 'A folder named after the selected application is created directly under qTest Requirements. Retries reuse it.'
                      : 'Each new report creates a folder directly under qTest Requirements, using its Target application name. Retrying a report reuses its original folder.'}
                  </dd>
                </div>
              </dl>
            ) : (
              <p className="text-sm text-muted-foreground">
                No qTest project connected.
              </p>
            )}

            <div className="space-y-2 rounded-lg border border-primary/30 bg-primary/5 p-4">
              <label htmlFor="qtest-upload-application" className="text-sm font-semibold text-primary">Application</label>
              <select
                id="qtest-upload-application"
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                value={application}
                disabled={!connectedProjectId || uploadingApi || applicationsLoading || Boolean(applicationsError)}
                onChange={(event) => setApplicationChoice({ scope: selectionScope, label: event.target.value })}
              >
                <option value="">Select a qTest application</option>
                {applications.filter((item) => item.value !== null).map((item) =>
                  <option key={item.label} value={item.label}>{item.label}</option>,
                )}
              </select>
              <p className="text-xs font-medium text-foreground">
                This is the qTest Application field assigned to every uploaded requirement.
                {applicationDeferred ? ' It also names the new qTest folder.' : ' The report folder remains unchanged.'}
                {' '}Retries must use the same application.
              </p>
              {applicationsLoading && <p role="status">Loading qTest applications...</p>}
              {applicationsError && <p role="alert">Could not load qTest applications: {applicationsError}</p>}
              {!applicationsLoading && !applicationsError && connectedProjectId && applications.length === 0 &&
                <p role="note">No active qTest applications are available for this project.</p>}
              {onRefreshApplications && <Button type="button" variant="outline" disabled={!connectedProjectId || uploadingApi || applicationsLoading} onClick={onRefreshApplications}>Refresh applications</Button>}
            </div>

            <label className="flex cursor-pointer items-start gap-3 rounded-lg border p-4 text-sm font-medium">
              <input
                type="checkbox"
                className="mt-1 h-5 w-5 shrink-0 accent-primary"
                checked={reviewed}
                disabled={
                  uploadingApi ||
                  destinationPending ||
                  !connectedProjectId ||
                  !application ||
                  applicationsLoading ||
                  Boolean(applicationsError)
                }
                onChange={(event) =>
                  setReviewedReport(
                    event.target.checked
                      ? reviewKey
                      : null,
                  )
                }
              />

              <span>
                I have reviewed all requirements in this
                report.
              </span>
            </label>

            {destinationPending && (
              <p
                role="note"
                className="text-sm text-amber-800"
              >
                Finish connecting qTest before reviewing and uploading.
              </p>
            )}

            <div
              role="group"
              aria-label="qTest API import"
              className="space-y-4"
            >
              <Button
                type="button"
                className="min-h-12 w-full gap-3 text-base"
                disabled={
                  uploadingApi ||
                  destinationPending ||
                  !connectedProjectId ||
                  !application ||
                  applicationsLoading ||
                  Boolean(applicationsError) ||
                  !reviewed ||
                  requirementCount === 0 ||
                  Boolean(
                    currentApiImport?.result?.success,
                  )
                }
                onClick={uploadViaApi}
              >
                <Upload
                  className="h-5 w-5 shrink-0"
                  aria-hidden="true"
                />

                {uploadingApi
                  ? 'Uploading to qTest...'
                  : 'Upload to qTest'}
              </Button>

              <p className="text-xs text-muted-foreground">
                Vera approval remains subject to the
                authorized qTest/Vera workflow.
              </p>

              {uploadingApi && currentApiImport && (
                <div className="space-y-2">
                  <p
                    className="text-sm text-muted-foreground"
                    aria-live="polite"
                  >
                    Uploading requirements to qTest...
                  </p>

                  <div
                    role="progressbar"
                    aria-label="Uploading requirements to qTest"
                    aria-valuetext="Upload in progress"
                    className="h-2 w-full overflow-hidden rounded-full bg-secondary"
                  >
                    <div className="qtest-upload-indicator h-full rounded-full bg-primary" />
                  </div>
                </div>
              )}

              {requirementCount === 0 && (
                <p className="text-sm text-muted-foreground">
                  This report has no requirements to
                  import.
                </p>
              )}

              {currentApiImport?.error && (
                <div
                  role="alert"
                  className="flex items-start gap-3 break-words rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800"
                >
                  <CircleAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
                  <div className="min-w-0 space-y-1">
                    <p className="font-semibold">Upload could not be completed</p>
                    <p>{currentApiImport.error}</p>
                  </div>
                </div>
              )}

              {currentApiImport?.result && (
                <div
                  className="space-y-4 text-sm"
                  role={
                    currentApiImport.result.success
                      ? 'status'
                      : 'alert'
                  }
                >
                  <p
                    className={`flex items-start gap-2 break-words font-medium ${
                      currentApiImport.result.success
                        ? 'text-emerald-700'
                        : 'text-destructive'
                    }`}
                  >
                    {currentApiImport.result.success ? (
                      <CircleCheck
                        className="mt-0.5 h-5 w-5 shrink-0"
                        aria-hidden="true"
                      />
                    ) : (
                      <CircleAlert
                        className="mt-0.5 h-5 w-5 shrink-0"
                        aria-hidden="true"
                      />
                    )}

                    <span>
                      {currentApiImport.result.message}
                    </span>
                  </p>

                  {currentApiImport.result
                    .project_url &&
                    uploadedRecords.length > 0 && (
                      <a
                        className="inline-flex font-semibold text-primary underline"
                        href={
                          currentApiImport.result
                            .project_url
                        }
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        View uploaded requirements in
                        qTest
                      </a>
                    )}

                  {uploadedRecords.some((record) =>
                    Boolean(record.qtest_url),
                  ) && (
                    <ul
                      className="flex max-h-40 flex-wrap gap-x-4 gap-y-2 overflow-auto"
                      aria-label="Uploaded qTest requirements"
                    >
                      {uploadedRecords
                        .filter(
                          (record) =>
                            record.qtest_url,
                        )
                        .map((record) => (
                          <li key={record.qtest_id}>
                            <a
                              className="font-medium text-primary underline"
                              href={
                                record.qtest_url
                              }
                              target="_blank"
                              rel="noopener noreferrer"
                            >
                              {
                                record.requirement_id
                              }
                            </a>
                          </li>
                        ))}
                    </ul>
                  )}

                  {visibleWarnings.map(
                    (warning, index) => (
                      <p
                        role="note"
                        key={`${index}-${warning}`}
                      >
                        {warning}
                      </p>
                    ),
                  )}

                  {!currentApiImport.result.success &&
                    (currentApiImport.result.created.length > 0 ||
                      currentApiImport.result.already_uploaded.length > 0) && (
                    <p>
                      Check qTest before retrying.
                      Records may already have been
                      created.
                    </p>
                  )}
                </div>
              )}
            </div>
          </section>
        </div>
      </section>
    )
  }

  /*
   * Normal results view. Step 4 content is not rendered
   * until the user selects Continue to qTest upload.
   */
  return (
    <section className="space-y-4">
      <h3 className="text-lg font-semibold">
        Requirements generated
      </h3>

      {requirementCount !== undefined && (
        <p className="text-xl font-semibold">
          {requirementCount}{' '}
          {requirementCount === 1
            ? 'requirement'
            : 'requirements'}{' '}
          in the generated report
        </p>
      )}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <a
          className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm transition-colors hover:border-primary/40 hover:bg-accent"
          aria-label="Download all artifacts as ZIP"
          href={requirementsApi.artifactsUrl(taskId)}
          download
        >
          <Archive
            className="h-5 w-5 shrink-0 text-primary"
            aria-hidden="true"
          />

          <span className="min-w-0">
            <span className="block font-semibold text-primary">
              Download all artifacts (ZIP)
            </span>

            <span className="mt-1 block text-xs text-muted-foreground">
              All generated files together
            </span>
          </span>
        </a>

        <a
          className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm transition-colors hover:border-primary/40 hover:bg-accent"
          aria-label="Download final requirements DOCX"
          href={requirementsApi.documentUrl(taskId)}
          download
        >
          <FileText
            className="h-5 w-5 shrink-0 text-primary"
            aria-hidden="true"
          />

          <span className="min-w-0">
            <span className="block font-semibold text-primary">
              Final requirements DOCX
            </span>

            <span className="mt-1 block text-xs text-muted-foreground">
              Read and review the report
            </span>
          </span>
        </a>

        <a
          className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm transition-colors hover:border-primary/40 hover:bg-accent"
          aria-label="Download canonical requirements JSON"
          href={requirementsApi.analysisUrl(taskId)}
          download
        >
          <Braces
            className="h-5 w-5 shrink-0 text-primary"
            aria-hidden="true"
          />

          <span className="min-w-0">
            <span className="block font-semibold text-primary">
              Canonical requirements JSON
            </span>

            <span className="mt-1 block text-xs text-muted-foreground">
              Structured analysis data
            </span>
          </span>
        </a>

        <a
          className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm transition-colors hover:border-primary/40 hover:bg-accent"
          aria-label="Download qTest requirements XLSX"
          href={requirementsApi.qtestUrl(taskId)}
          download
        >
          <FileInput
            className="h-5 w-5 shrink-0 text-primary"
            aria-hidden="true"
          />

          <span className="min-w-0">
            <span className="block font-semibold text-primary">
              qTest requirements XLSX
            </span>

            <span className="mt-1 block text-xs text-muted-foreground">
              Workbook for qTest import
            </span>
          </span>
        </a>
      </div>

      {onOpenQtestStep && (
        <div className="space-y-3 border-t pt-6">
          <p className="text-sm text-muted-foreground">
            Your report is ready to download. Continue
            to optional Step 4 to connect qTest and
            upload the reviewed requirements.
          </p>

          <Button
            type="button"
            onClick={onOpenQtestStep}
          >
            Continue to qTest upload

            <ArrowRight
              className="ml-2 h-4 w-4"
              aria-hidden="true"
            />
          </Button>
        </div>
      )}
    </section>
  )
}
