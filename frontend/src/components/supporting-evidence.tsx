import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, Files, FileText, Sheet, ChevronDown } from 'lucide-react'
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
  const [expandedSections, setExpandedSections] = useState({
    design: false,
    requirements: false,
    jira: false,
  })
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

  return <div aria-label="Supporting evidence inputs" className="border-t border-secondary">
    <div className="px-4 py-4 space-y-4">
      <div className="space-y-1">
        <h4 className="text-sm font-semibold text-foreground">Supporting evidence</h4>
        <p className="text-xs text-muted-foreground">Upload design documents, requirements, or Jira stories to provide context for analysis</p>
      </div>
      <div className="space-y-0 rounded-lg border border-secondary bg-white overflow-hidden">
        <button
          onClick={() => setExpandedSections(s => ({ ...s, design: !s.design }))}
          className="w-full flex items-center justify-between px-4 py-3 hover:bg-secondary/40 transition-colors"
        >
          <div className="flex items-center gap-3 flex-1">
            <span className={`transition-transform duration-200 ${expandedSections.design ? 'rotate-90' : ''}`}>
              <ChevronDown className="h-4 w-4 text-muted-foreground" />
            </span>
            <div className="flex flex-col gap-0.5 text-left">
              <div className="text-sm font-semibold text-foreground">Design Documents</div>
              {!expandedSections.design && <div className="text-xs text-muted-foreground">Architecture, diagrams, mockups</div>}
            </div>
          </div>
        </button>
        
        {expandedSections.design && (
          <div className="px-4 py-3 bg-secondary/20 border-t border-secondary space-y-3 animate-in fade-in-50 duration-200">
            <div className="space-y-2">
              <div className="text-sm text-muted-foreground font-medium">
                Supported: DOCX, PDF, TXT, MD • Max 50 MB per file
              </div>
              <p className="text-xs text-muted-foreground leading-relaxed">
                Use this section for system architecture diagrams, UI mockups, design specifications, and visual documentation.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-blue-100 text-blue-800">Architecture</span>
              <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-purple-100 text-purple-800">UI/UX</span>
              <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-green-100 text-green-800">Diagrams</span>
            </div>
            <div className="mt-3 p-3 bg-blue-50 rounded border border-blue-200">
              <p className="text-xs text-blue-900">💡 Tip: Include system architecture diagrams, wireframes, mockups, or design specifications to help analyze UI/UX impact</p>
            </div>
            <FileUpload id="design-files"
                  title="" action="Upload" compact={false} formats=""
              maxFileBytes={maxFileBytes}
              accept=".docx,.pdf,.txt,.md" icon={FileText} files={uploads.design_files}
              onChange={(files) => onChange((current) => ({ ...current, design_files: files }))}
              ribbonMode={false} />
          </div>
        )}
      </div>

      {/* Requirements Section */}
      <div className="border-b border-secondary last:border-b-0">
        <button
          onClick={() => setExpandedSections(s => ({ ...s, requirements: !s.requirements }))}
          className="w-full flex items-center justify-between px-4 py-3 hover:bg-secondary/40 transition-colors"
        >
          <div className="flex items-center gap-3 flex-1">
            <span className={`transition-transform duration-200 ${expandedSections.requirements ? 'rotate-90' : ''}`}>
              <ChevronDown className="h-4 w-4 text-muted-foreground" />
            </span>
            <div className="flex flex-col gap-0.5 text-left">
              <div className="text-sm font-semibold text-foreground">Requirements</div>
              {!expandedSections.requirements && <div className="text-xs text-muted-foreground">Business specs, acceptance criteria</div>}
            </div>
          </div>
        </button>
        
        {expandedSections.requirements && (
          <div className="px-4 py-3 bg-secondary/20 border-t border-secondary space-y-3 animate-in fade-in-50 duration-200">
            <div className="space-y-2">
              <div className="text-sm text-muted-foreground font-medium">
                Supported: XLSX, XLS, TXT, MD • Max 50 MB per file
              </div>
              <p className="text-xs text-muted-foreground leading-relaxed">
                Use this section for business requirements, acceptance criteria, feature specifications, and requirement matrices.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-blue-100 text-blue-800">Specifications</span>
              <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-amber-100 text-amber-800">Business Rules</span>
              <span className="inline-flex items-center px-2.5 py-1 rounded-full text-xs font-medium bg-teal-100 text-teal-800">Acceptance Tests</span>
            </div>
            <div className="mt-3 p-3 bg-amber-50 rounded border border-amber-200">
              <p className="text-xs text-amber-900">💡 Tip: Upload requirement documents, feature matrices, or acceptance criteria to validate test coverage</p>
            </div>
            <FileUpload id="requirements-files"
                  title="" action="Upload" compact={false} formats=""
              maxFileBytes={maxFileBytes}
              accept=".xlsx,.xls,.txt,.md" icon={Sheet} files={uploads.requirements_files}
              onChange={(files) => onChange((current) => ({ ...current, requirements_files: files }))}
              ribbonMode={false} />
          </div>
        )}
      </div>

      {/* Jira Stories Section */}
      <div>
        <button
          onClick={() => setExpandedSections(s => ({ ...s, jira: !s.jira }))}
          className="w-full flex items-center justify-between px-4 py-3 hover:bg-secondary/40 transition-colors"
        >
          <div className="flex items-center gap-3 flex-1">
            <span className={`transition-transform duration-200 ${expandedSections.jira ? 'rotate-90' : ''}`}>
              <ChevronDown className="h-4 w-4 text-muted-foreground" />
            </span>
            <div className="flex flex-col gap-0.5 text-left">
              <div className="text-sm font-semibold text-foreground">Jira Stories</div>
              {!expandedSections.jira && <div className="text-xs text-muted-foreground">Import from Jira or upload locally</div>}
            </div>
          </div>
        </button>
        
        {expandedSections.jira && (
          <div className="px-4 py-3 bg-secondary/20 border-t border-secondary space-y-4 animate-in fade-in-50 duration-200">
            {/* Choice Header */}
            <div className="space-y-1">
              <p className="text-sm font-semibold text-foreground">Select how to add stories</p>
              <p className="text-xs text-muted-foreground">Choose local upload for files you have, or Jira to fetch stories directly from your project</p>
            </div>

            {/* Option 1: Upload Files */}
            <label className="cursor-pointer block">
              <input ref={jiraChoice} type="radio" name="jira-story-source" value="files" checked={source === 'files'} disabled={busy}
                className="sr-only peer" onChange={() => {
                  setSource('files'); setFailure(''); setMessage('')
                }} />
              <div className="peer-checked:ring-2 peer-checked:ring-primary peer-checked:ring-offset-2 rounded-lg border-2 peer-checked:border-primary border-secondary hover:border-primary/50 transition-all p-4 bg-white hover:bg-secondary/20">
                <div className="flex items-start gap-4">
                  {/* Selection Circle */}
                  <div className="flex-shrink-0 mt-1">
                    <span className="inline-flex h-5 w-5 rounded-full border-2 border-secondary peer-checked:border-primary peer-checked:bg-primary items-center justify-center bg-white">
                      {source === 'files' && <span className="h-2 w-2 bg-white rounded-full"></span>}
                    </span>
                  </div>
                  
                  {/* Title and Description */}
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <p className="font-semibold text-sm text-foreground">Upload Files</p>
                      <span className="inline-flex px-2 py-0.5 rounded-full bg-blue-100 text-blue-800 text-xs font-medium">Local</span>
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">Upload JSON, TXT, or MD files from your computer (Max 50 MB per file)</p>
                  </div>
                </div>

                {/* Upload Section - Shows when selected */}
                {source === 'files' && (
                  <div className="mt-4 pt-4 border-t border-secondary/30 animate-in fade-in-50 duration-200">
                    <FileUpload id="story-files"
                      title="" action="Upload Files" compact={false} formats=""
                      maxFileBytes={maxFileBytes}
                      accept=".json,.txt,.md" icon={Files} files={uploads.story_files}
                      onChange={(files) => onChange((current) => ({ ...current, story_files: files }))}
                      ribbonMode={false} />
                  </div>
                )}
              </div>
            </label>

            {/* Option 2: Fetch from Jira */}
            <label className="cursor-pointer block">
              <input type="radio" name="jira-story-source" value="jira" checked={source === 'jira'} disabled={busy}
                className="sr-only peer" onChange={() => {
                  setSource('jira'); setJiraOpen(true); setFailure(''); setMessage('')
                }} />
              <div className="peer-checked:ring-2 peer-checked:ring-primary peer-checked:ring-offset-2 rounded-lg border-2 peer-checked:border-primary border-secondary hover:border-primary/50 transition-all p-4 bg-white hover:bg-secondary/20">
                <div className="flex items-start gap-4">
                  {/* Selection Circle */}
                  <div className="flex-shrink-0 mt-1">
                    <span className="inline-flex h-5 w-5 rounded-full border-2 border-secondary peer-checked:border-primary peer-checked:bg-primary items-center justify-center bg-white">
                      {source === 'jira' && <span className="h-2 w-2 bg-white rounded-full"></span>}
                    </span>
                  </div>
                  
                  {/* Title and Description */}
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <p className="font-semibold text-sm text-foreground">Fetch from Jira</p>
                      <span className="inline-flex px-2 py-0.5 rounded-full bg-purple-100 text-purple-800 text-xs font-medium">Connected</span>
                    </div>
                    <p className="text-xs text-muted-foreground mt-1">Connect to Jira and fetch stories by issue key (Up to 20 stories at once)</p>
                  </div>
                </div>

                {/* Jira Action Section - Shows when selected */}
                {source === 'jira' && (
                  <div className="mt-4 pt-4 border-t border-secondary/30 space-y-3 animate-in fade-in-50 duration-200">
                    <Button type="button" variant="default" size="lg" onClick={() => setJiraOpen(true)} disabled={busy} className="w-full gap-2 font-semibold">
                      <Download className="h-5 w-5" aria-hidden="true" />
                      <span>{connected ? 'Fetch Stories Now' : 'Connect to Jira Account'}</span>
                    </Button>
                    {!connected && <p className="text-xs text-muted-foreground">You need to authorize Jira access to proceed</p>}
                  </div>
                )}
              </div>
            </label>

            {/* Smart Tips Section */}
            <div className="mt-4 pt-4 border-t border-secondary/30 space-y-3">
              <div className="bg-purple-50 p-3 rounded border border-purple-200">
                <p className="text-xs font-semibold text-purple-900 mb-2">When to use each option:</p>
                <ul className="text-xs text-purple-800 space-y-1">
                  <li>• <strong>Upload Files:</strong> Use JSON/TXT/MD exports from Jira or external sources</li>
                  <li>• <strong>Fetch from Jira:</strong> Real-time connection to your Jira project - best for current stories</li>
                </ul>
              </div>
            </div>
          </div>
        )}
      </div>
      
      {/* Jira dialog */}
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
                {busy ? 'Fetching...' : 'Fetch'}
              </Button>
            </div>
          </div>
          {failure && <p role="alert" className="mt-4 break-words text-destructive">{failure}</p>}
        </DialogContent>
      </Dialog>

      {/* Status messages */}
      {failure && !jiraOpen && <p role="alert" className="mt-4 break-words text-sm text-destructive">{failure}</p>}
      {message && <p role="status" className="mt-4 break-words text-sm text-green-600">{message}</p>}
    </div>
  </div>
}