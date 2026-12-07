import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, Files, FileText, KeyRound, Sheet, Upload } from 'lucide-react'
import { ConnectionSettings } from './connection-settings'
import { FileUpload } from './file-upload'
import { Button } from './ui/button'
import { Input } from './ui/input'
import { Label } from './ui/label'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog'
import { errorMessage, requirementsApi, type Uploads } from '../lib/requirements-api'

export function SupportingEvidence({ uploads, onChange, onBusyChange, maxFileBytes }: {
  uploads: Uploads
  onChange: (update: (current: Uploads) => Uploads) => void
  onBusyChange: (busy: boolean) => void
  maxFileBytes?: number
}) {
  const [source, setSource] = useState<'files' | 'jira'>('files')
  const [jiraOpen, setJiraOpen] = useState(false)
  const jiraChoice = useRef<HTMLInputElement>(null)
  const [identifiers, setIdentifiers] = useState('')
  const [busy, setBusy] = useState(false)
  const inFlight = useRef(false)
  const [failure, setFailure] = useState('')
  const [message, setMessage] = useState('')
  const connections = useQuery({ queryKey: ['connections'], queryFn: requirementsApi.connections })
  const connected = !connections.isError && connections.data?.jira_connected

  async function fetchEvidence() {
    if (inFlight.current || !connected || source === 'files') return
    setFailure('')
    setMessage('')
    const values = [...new Set(identifiers.trim().split(/[\s,;]+/).filter(Boolean))]
    if (!values.length || values.length > 20) {
      setFailure('Enter between 1 and 20 record identifiers.')
      return
    }
    if (values.some((value) => !/^[A-Za-z][A-Za-z0-9_]*-\d+$/.test(value))) {
      setFailure('Use Jira issue keys such as TIP-123.')
      return
    }
    inFlight.current = true
    setBusy(true)
    onBusyChange(true)
    try {
      const imported = await requirementsApi.fetchJiraEvidence(values)
      const files = imported.files.map((item) => new File([item.content], item.name, {
        type: 'application/json',
      }))
      const names = new Set(files.map((file) => file.name))
      onChange((current) => ({ ...current, story_files: [
        ...current.story_files.filter((file) => !names.has(file.name)), ...files,
      ] }))
      setMessage(`${files.length} Jira ${files.length === 1 ? 'story' : 'stories'} added to supporting evidence.`)
      setJiraOpen(false)
    } catch (error: unknown) {
      setFailure(errorMessage(error))
    } finally {
      inFlight.current = false
      setBusy(false)
      onBusyChange(false)
    }
  }

  return <section aria-label="Supporting evidence inputs" className="workflow-panel space-y-5">
    <h3 className="text-xl font-semibold">Supporting evidence</h3>
    <p className="text-sm text-muted-foreground">Upload documents or fetch Jira stories to supply business context for the generated requirements.</p>
    <div className="space-y-4">
      <FileUpload id="design-files"
        title="Design documents" action="Upload designs" compact formats="DOCX, PDF, TXT, MD"
        maxFileBytes={maxFileBytes}
        accept=".docx,.pdf,.txt,.md" icon={FileText} files={uploads.design_files}
        onChange={(files) => onChange((current) => ({ ...current, design_files: files }))} />
      <FileUpload id="requirements-files"
        title="Existing requirements" action="Upload requirements" compact formats="XLSX, XLS, TXT, MD"
        maxFileBytes={maxFileBytes}
        accept=".xlsx,.xls,.txt,.md" icon={Sheet} files={uploads.requirements_files}
        onChange={(files) => onChange((current) => ({ ...current, requirements_files: files }))} />
      <FileUpload id="story-files"
        title="Jira stories" action="Upload stories" compact formats={source === 'files' ? 'JSON, TXT, MD' : undefined}
        maxFileBytes={maxFileBytes}
        showUpload={source === 'files'}
        accept=".json,.txt,.md" icon={Files} files={uploads.story_files}
        onChange={(files) => onChange((current) => ({ ...current, story_files: files }))}>
        <div role="radiogroup" aria-label="Jira story source" className="grid grid-cols-2 gap-2">
          {([
            { value: 'files', label: 'Local upload', icon: Upload },
            { value: 'jira', label: 'Jira account', icon: KeyRound },
          ] as const).map(({ value, label, icon: Icon }) => <label key={value} className="min-w-0 cursor-pointer">
            <input ref={value === 'jira' ? jiraChoice : undefined} type="radio" name="jira-story-source" value={value} checked={source === value} disabled={busy}
              className="peer sr-only" onChange={() => {
                setSource(value); setJiraOpen(value === 'jira'); setFailure(''); setMessage('')
              }} />
            <span className="flex h-full min-h-11 items-center justify-center gap-2 rounded-md border border-input px-3 py-2 text-center text-sm font-medium peer-checked:border-primary peer-checked:bg-secondary peer-checked:text-primary peer-focus-visible:outline-2 peer-focus-visible:outline-ring peer-disabled:opacity-50">
              <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />{label}
            </span>
          </label>)}
        </div>
        {source === 'jira' && <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">{connected ? 'Jira connected. Fetch stories by issue key.' : 'Connect your Jira account to fetch stories.'}</p>
          <Button type="button" variant="outline" onClick={() => setJiraOpen(true)}>Manage Jira stories</Button>
        </div>}
        <Dialog open={jiraOpen} onOpenChange={(open) => { if (!busy) setJiraOpen(open) }}>
          <DialogContent onCloseAutoFocus={(event) => { event.preventDefault(); jiraChoice.current?.focus() }}>
            <DialogHeader>
              <DialogTitle>Jira account</DialogTitle>
              <DialogDescription className="mt-2">Connect your account, then fetch up to 20 issue keys. Fetched stories are added to your supporting evidence.</DialogDescription>
            </DialogHeader>
            <ConnectionSettings services={['jira']} embedded />
            <div className="mt-5 space-y-2 border-t pt-4">
            <Label htmlFor="evidence-identifiers">Jira issue keys</Label>
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
              <Input id="evidence-identifiers" value={identifiers} maxLength={1000} disabled={busy}
                placeholder="TIP-123, TIP-456"
                onChange={(event) => setIdentifiers(event.target.value)}
                onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); void fetchEvidence() } }} />
              <Button type="button" disabled={busy || !connected || !identifiers.trim()} onClick={() => void fetchEvidence()}>
                <Download className="mr-2 h-4 w-4 shrink-0" aria-hidden="true" />
                {busy ? 'Fetching evidence...' : 'Fetch stories'}
              </Button>
            </div>
            </div>
            {failure && <p role="alert" className="mt-4 break-words text-destructive">{failure}</p>}
          </DialogContent>
        </Dialog>
        {failure && !jiraOpen && <p role="alert" className="mt-4 break-words text-destructive">{failure}</p>}
        {message && <p role="status" className="mt-4">{message}</p>}
      </FileUpload>
    </div>
  </section>
}