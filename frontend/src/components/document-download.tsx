import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { Archive, Braces, CircleAlert, CircleCheck, FileInput, FileText, Upload } from 'lucide-react'
import { Button } from './ui/button'
import { errorMessage, requirementsApi, type QTestUploadResult } from '../lib/requirements-api'

export function DocumentDownload({
  taskId,
  automatically,
  projectName = 'Project',
  connectedProjectId,
  connectedModuleId,
  requirementCount,
  connectionControls,
}: {
  taskId: string
  automatically: boolean
  projectName?: string
  connectedProjectId?: number | null
  connectedModuleId?: number | null
  requirementCount?: number
  connectionControls?: ReactNode
}) {
  const started = useRef<string | null>(null)
  const [failure, setFailure] = useState('')
  const [reviewedReport, setReviewedReport] = useState<string | null>(null)
  const reviewKey = JSON.stringify([taskId, connectedProjectId, connectedModuleId ?? null])
  const reviewed = reviewedReport === reviewKey
  const operationInFlight = useRef(false)
  const [uploadingApi, setUploadingApi] = useState(false)
  const [apiImport, setApiImport] = useState<{
    scope: string
    result?: QTestUploadResult
    error?: string
  } | null>(null)
  const currentApiImport = apiImport?.scope === reviewKey ? apiImport : null
  const currentReviewKey = useRef(reviewKey)
  useLayoutEffect(() => {
    currentReviewKey.current = reviewKey
  }, [reviewKey])

  const uploadViaApi = async () => {
    if (operationInFlight.current || !reviewed || currentApiImport?.result?.success) return
    const project = connectedProjectId
    if (!project || !Number.isSafeInteger(project) || project <= 0) {
      setApiImport({ scope: reviewKey, error: 'Connect qTest before uploading requirements.' })
      return
    }
    const moduleId = connectedModuleId ?? null
    if (moduleId !== null && (!Number.isSafeInteger(moduleId) || moduleId <= 0)) {
      setApiImport({ scope: reviewKey, error: 'Resolve a valid destination, or use the Requirements root.' })
      return
    }
    if (requirementCount === 0) {
      setApiImport({ scope: reviewKey, error: 'This report has no requirements to import.' })
      return
    }
    operationInFlight.current = true
    setUploadingApi(true)
    setApiImport({ scope: reviewKey })
    try {
      const result = await requirementsApi.uploadQtest(taskId, project, moduleId, undefined, false, false, true, true)
      if (currentReviewKey.current === reviewKey) setApiImport({ scope: reviewKey, result })
    } catch (error: unknown) {
      if (currentReviewKey.current === reviewKey) setApiImport({ scope: reviewKey, error: errorMessage(error) })
    } finally {
      operationInFlight.current = false
      setUploadingApi(false)
    }
  }

  useEffect(() => {
    if (!automatically || started.current === taskId) return
    started.current = taskId
    requirementsApi
      .download(taskId)
      .then((document) => {
        const url = URL.createObjectURL(document)
        const link = window.document.createElement('a')
        link.href = url
        const slug = projectName.replace(/[^A-Za-z0-9._-]+/g, '-').replace(/^-|-$/g, '') || 'project'
        link.download = `TIP-Final-Requirements-${slug}.docx`
        window.document.body.appendChild(link)
        link.click()
        link.remove()
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      })
      .catch((error: unknown) => setFailure(errorMessage(error)))
  }, [automatically, projectName, taskId])

  return (
    <section className="space-y-4">
      {failure && (
        <p role="alert">
          Automatic DOCX download failed: {failure}. Use the links below to retry.
        </p>
      )}
      <h3 className="text-lg font-semibold">Requirements generated</h3>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <a className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm transition-colors hover:border-primary/40 hover:bg-accent"
          aria-label="Download all artifacts (ZIP)" href={requirementsApi.artifactsUrl(taskId)} download>
          <Archive className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0"><span className="block font-semibold text-primary">Download all artifacts (ZIP)</span>
            <span className="mt-1 block text-xs text-muted-foreground">All generated files together</span></span>
        </a>
        <a className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm transition-colors hover:border-primary/40 hover:bg-accent"
          aria-label="Final requirements DOCX" href={requirementsApi.documentUrl(taskId)} download>
          <FileText className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0"><span className="block font-semibold text-primary">Final requirements DOCX</span>
            <span className="mt-1 block text-xs text-muted-foreground">Read and review the report</span></span>
        </a>
        <a className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm transition-colors hover:border-primary/40 hover:bg-accent"
          aria-label="Canonical requirements JSON" href={requirementsApi.analysisUrl(taskId)} download>
          <Braces className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0"><span className="block font-semibold text-primary">Canonical requirements JSON</span>
            <span className="mt-1 block text-xs text-muted-foreground">Structured analysis data</span></span>
        </a>
        <a className="flex items-start gap-3 rounded-lg border bg-card p-4 text-sm transition-colors hover:border-primary/40 hover:bg-accent"
          aria-label="qTest requirements XLSX" href={requirementsApi.qtestUrl(taskId)} download>
          <FileInput className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          <span className="min-w-0"><span className="block font-semibold text-primary">qTest requirements XLSX</span>
            <span className="mt-1 block text-xs text-muted-foreground">Workbook for qTest import</span></span>
        </a>
      </div>
      <section className="space-y-6 border-t pt-6" aria-label="Upload generated requirements to qTest">
        <h3 className="flex items-center gap-3 text-2xl font-semibold"><Upload className="h-6 w-6 text-primary" aria-hidden="true" />Upload to qTest</h3>
        <div className={connectionControls ? 'qtest-publish-layout' : 'space-y-4'}>
        {connectionControls && <fieldset disabled={uploadingApi} aria-label="qTest connection settings" className="qtest-connection-pane">
          <h4 className="qtest-pane-title">Connection</h4>
          {connectionControls}
        </fieldset>}
        <section aria-label="Review and upload requirements" className={connectionControls ? 'qtest-review-pane' : 'min-w-0 space-y-5'}>
        {connectionControls && <h4 className="qtest-pane-title">Report review</h4>}
        {requirementCount !== undefined && <p className="text-xl font-semibold">{requirementCount} {requirementCount === 1 ? 'requirement' : 'requirements'} in the generated report</p>}
        {connectedProjectId ? <dl className="grid grid-cols-2 gap-4 border-y py-4 text-sm">
          <div className="space-y-1"><dt className="text-muted-foreground">Project</dt><dd className="font-semibold tabular-nums">{connectedProjectId}</dd></div>
          <div className="min-w-0 space-y-1"><dt className="text-muted-foreground">Destination</dt><dd className="break-words font-semibold">{connectedModuleId ? `Module ${connectedModuleId}` : 'Project root'}</dd></div>
        </dl> : <p className="text-sm text-muted-foreground">No qTest project connected.</p>}
        <label className="flex cursor-pointer items-start gap-3 py-2 text-base font-medium">
          <input type="checkbox" className="mt-1 h-5 w-5 shrink-0 accent-primary" checked={reviewed} disabled={uploadingApi || !connectedProjectId}
            onChange={(event) => setReviewedReport(event.target.checked ? reviewKey : null)} />
          I have reviewed all requirements in this report.
        </label>
        <div role="group" aria-label="qTest API import" className="space-y-4">
          <Button type="button" className="min-h-12 w-full gap-3 text-base"
            disabled={uploadingApi || !connectedProjectId || !reviewed || requirementCount === 0
              || Boolean(currentApiImport?.result?.success)}
            onClick={uploadViaApi}>
            <Upload className="h-5 w-5 shrink-0" aria-hidden="true" />
            {uploadingApi ? 'Uploading to qTest...' : 'Upload to qTest'}
          </Button>
          <p className="text-xs text-muted-foreground">Vera approval remains subject to the authorized qTest/Vera workflow.</p>
          {uploadingApi && currentApiImport && <div className="space-y-2">
            <p className="text-sm text-muted-foreground" aria-live="polite">Uploading requirements to qTest...</p>
            <div role="progressbar" aria-label="Uploading requirements to qTest"
              aria-valuetext="Upload in progress" className="h-2 w-full overflow-hidden rounded-full bg-secondary">
              <div className="qtest-upload-indicator h-full rounded-full bg-primary" />
            </div>
          </div>}
          {requirementCount === 0 && <p className="text-sm text-muted-foreground">This report has no requirements to import.</p>}
          {currentApiImport?.error && <p role="alert" className="break-words rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {currentApiImport.error} Check qTest before retrying an interrupted request.
          </p>}
          {currentApiImport?.result && <div className="space-y-4 text-sm" role={currentApiImport.result.success ? 'status' : 'alert'}>
            <p className={`flex items-start gap-2 break-words font-medium ${currentApiImport.result.success ? 'text-emerald-700' : 'text-destructive'}`}>
              {currentApiImport.result.success ? <CircleCheck className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
                : <CircleAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />}
              <span>{currentApiImport.result.message}</span>
            </p>
            {currentApiImport.result.warnings?.filter((warning) => !warning.startsWith(
              'Unmapped or read-only TIP metadata was omitted from qTest and remains in the workbook:',
            )).filter((warning) => !currentApiImport.result?.success
              || !(warning.startsWith('Field settings were denied (HTTP 403).')
                || warning.startsWith('Priority was unspecified for ')))
              .map((warning, index) => <p role="note" key={index}>{warning}</p>)}
            {!currentApiImport.result.success && <p>Check qTest before retrying; records may already have been created.</p>}
          </div>}
        </div>
        </section>
        </div>
      </section>
    </section>
  )
}