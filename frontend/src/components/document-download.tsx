import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Archive, Braces, FileInput, FileText, Upload } from 'lucide-react'
import { Button } from './ui/button'
import { errorMessage, requirementsApi, type QTestUploadResult } from '../lib/requirements-api'

export function DocumentDownload({
  taskId,
  automatically,
  projectName = 'Project',
  connectedProjectId,
  connectedModuleId,
  requirementCount,
}: {
  taskId: string
  automatically: boolean
  projectName?: string
  connectedProjectId?: number | null
  connectedModuleId?: number | null
  requirementCount?: number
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
      setApiImport({ scope: reviewKey, error: 'Connect qTest on the dashboard before importing.' })
      return
    }
    const moduleId = connectedModuleId ?? null
    if (moduleId !== null && (!Number.isSafeInteger(moduleId) || moduleId <= 0)) {
      setApiImport({ scope: reviewKey, error: 'Set a valid module ID on the dashboard, or leave it blank for the Requirements root.' })
      return
    }
    if (requirementCount === 0) {
      setApiImport({ scope: reviewKey, error: 'This report has no requirements to import.' })
      return
    }
    const destination = moduleId === null ? 'Requirements root' : `module ${moduleId}`
    if (!window.confirm(
      `Create ${requirementCount ?? 'the reviewed'} requirements in qTest project ${project}, ${destination} via the API? `
      + 'TIP will try to read and validate the project field definitions before creating records. '
      + 'If field settings are forbidden (HTTP 403), approve mapping Status, Priority, Type, Application, and Testable '
      + 'using exact field IDs and option values read from existing project requirements. '
      + 'TIP will stop before creating records if a populated workbook value cannot be mapped unambiguously. '
      + 'Blank Priority values are left unassigned; qTest may apply a default or reject creation if Priority is mandatory. '
      + 'An APM-only Application value must identify one observed application option. '
      + 'Other populated Excel values, including optional Sprint and Project Details, will be preserved in Description. '
      + 'Observed values do not prove field writability or a complete schema; qTest may still reject additional required fields. '
      + 'Check qTest for existing requirements before continuing. '
      + 'Unmatched or read-only TIP metadata, including local requirement references, will be preserved in Description. '
      + 'No browser automation is used. This does not grant Vera approval.',
    )) return
    operationInFlight.current = true
    setUploadingApi(true)
    setApiImport({ scope: reviewKey })
    try {
      const result = await requirementsApi.uploadQtest(taskId, project, moduleId, undefined, true, false, true)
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
      <div className="rounded-xl border bg-background p-4 sm:p-5">
        <h4 className="text-lg font-semibold">qTest</h4>
        <p className="mt-2 break-words text-sm text-muted-foreground">
          {connectedProjectId
            ? `Project ${connectedProjectId} / Requirements / ${connectedModuleId ? `Module ${connectedModuleId}` : 'Project root'}`
            : 'Connect qTest on the dashboard before importing.'}
          {' '}If an import is interrupted, check qTest before retrying.
        </p>
        {requirementCount !== undefined && <p className="mt-2 text-sm">{requirementCount} requirements in the generated report</p>}
        <label className="mt-4 flex items-start gap-3 rounded-lg border bg-card p-3 text-sm font-medium">
          <input type="checkbox" className="mt-1 h-4 w-4 shrink-0" checked={reviewed} disabled={uploadingApi || !connectedProjectId}
            onChange={(event) => setReviewedReport(event.target.checked ? reviewKey : null)} />
          I have reviewed all requirements in this report.
        </label>
        <p className="mt-2 text-xs text-muted-foreground">Vera approval remains subject to the authorized qTest/Vera workflow.</p>
        <div role="group" aria-label="qTest API import" className="mt-4 space-y-3">
          <Button type="button" className="h-auto min-h-10 gap-2 whitespace-normal"
            disabled={uploadingApi || !connectedProjectId || !reviewed || requirementCount === 0
              || Boolean(currentApiImport?.result?.success)}
            onClick={uploadViaApi}>
            <Upload className="h-4 w-4" aria-hidden="true" />
            {uploadingApi ? 'Importing via API...' : 'Import via qTest API'}
          </Button>
          {requirementCount === 0 && <p className="text-sm text-muted-foreground">This report has no requirements to import.</p>}
          {currentApiImport?.error && <p role="alert" className="break-words rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {currentApiImport.error} Check qTest before retrying an interrupted request.
          </p>}
          {currentApiImport?.result && <div className="space-y-2 text-sm" role={currentApiImport.result.success ? 'status' : 'alert'}>
            <p>{currentApiImport.result.message}</p>
            {currentApiImport.result.warnings?.map((warning, index) => <p role="note" key={index}>{warning}</p>)}
            <p>
              Created now: {currentApiImport.result.created.length}.
              {' '}Previously imported: {currentApiImport.result.already_uploaded.length}.
              {currentApiImport.result.remaining_requirements !== undefined && <> Remaining: {currentApiImport.result.remaining_requirements}.</>}
            </p>
            {currentApiImport.result.created.length > 0 && <p className="break-words">
              Created qTest IDs: {currentApiImport.result.created.map((item) => `${item.requirement_id} → ${item.qtest_id}`).join(', ')}
            </p>}
            {!currentApiImport.result.success && <p>Check qTest before retrying; records may already have been created.</p>}
          </div>}
        </div>
      </div>
    </section>
  )
}