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
    <div className="px-4 py-4 space-y-3">
      <div>
        <h4 className="text-sm font-semibold text-foreground mb-3">Supporting evidence</h4>
        <p className="text-xs text-muted-foreground mb-4">Upload design documents, requirements, or Jira stories to provide context for analysis</p>
        
        {/* Compact Button-based Popover-Style Layout */}
        <div className="space-y-2">
          
          {/* Design Documents - Compact Pop-out */}
          <div className="border border-secondary rounded-lg bg-white hover:bg-secondary/30 transition-colors">
            <button
              onClick={() => setExpandedSections(s => ({ ...s, design: !s.design }))}
              className="w-full flex items-center justify-between px-3 py-2.5 hover:bg-secondary/20 transition-colors"
            >
              <div className="flex items-center gap-2 flex-1 min-w-0">
                <span className={`flex-shrink-0 transition-transform duration-200 ${expandedSections.design ? 'rotate-90' : ''}`}>
                  <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
                </span>
                <div className="flex flex-col gap-0 text-left min-w-0">
                  <div className="text-xs font-semibold text-foreground">Design Documents</div>
                  <div className="text-xs text-muted-foreground truncate">Architecture, diagrams, mockups</div>
                </div>
              </div>
            </button>
            
            {expandedSections.design && (
              <div className="px-3 py-3 bg-secondary/15 border-t border-secondary space-y-2 animate-in fade-in-50 duration-200">
                <p className="text-xs text-muted-foreground">Supported: DOCX, PDF, TXT, MD • Max 50 MB</p>
                <p className="text-xs text-muted-foreground leading-tight">Use this section for system architecture diagrams, UI mockups, design specifications, and visual documentation.</p>
                <div className="flex flex-wrap gap-1.5">
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-blue-100 text-blue-800">Architecture</span>
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-purple-100 text-purple-800">UI/UX</span>
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-green-100 text-green-800">Diagrams</span>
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

          {/* Requirements - Compact Pop-out */}
          <div className="border border-secondary rounded-lg bg-white hover:bg-secondary/30 transition-colors">
            <button
              onClick={() => setExpandedSections(s => ({ ...s, requirements: !s.requirements }))}
              className="w-full flex items-center justify-between px-3 py-2.5 hover:bg-secondary/20 transition-colors"
            >
              <div className="flex items-center gap-2 flex-1 min-w-0">
                <span className={`flex-shrink-0 transition-transform duration-200 ${expandedSections.requirements ? 'rotate-90' : ''}`}>
                  <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
                </span>
                <div className="flex flex-col gap-0 text-left min-w-0">
                  <div className="text-xs font-semibold text-foreground">Requirements</div>
                  <div className="text-xs text-muted-foreground truncate">Business specs, acceptance criteria</div>
                </div>
              </div>
            </button>
            
            {expandedSections.requirements && (
              <div className="px-3 py-3 bg-secondary/15 border-t border-secondary space-y-2 animate-in fade-in-50 duration-200">
                <p className="text-xs text-muted-foreground">Supported: XLSX, XLS, TXT, MD • Max 50 MB</p>
                <p className="text-xs text-muted-foreground leading-tight">Use this section for business requirements, acceptance criteria, feature specifications, and requirement matrices.</p>
                <div className="flex flex-wrap gap-1.5">
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-blue-100 text-blue-800">Specifications</span>
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-800">Business Rules</span>
                  <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-teal-100 text-teal-800">Acceptance Tests</span>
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

          {/* Jira Stories - Compact Pop-out */}
          <div className="border border-secondary rounded-lg bg-white hover:bg-secondary/30 transition-colors">
            <button
              onClick={() => setExpandedSections(s => ({ ...s, jira: !s.jira }))}
              className="w-full flex items-center justify-between px-3 py-2.5 hover:bg-secondary/20 transition-colors"
            >
              <div className="flex items-center gap-2 flex-1 min-w-0">
                <span className={`flex-shrink-0 transition-transform duration-200 ${expandedSections.jira ? 'rotate-90' : ''}`}>
                  <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
                </span>
                <div className="flex flex-col gap-0 text-left min-w-0">
                  <div className="text-xs font-semibold text-foreground">Jira Stories</div>
                  <div className="text-xs text-muted-foreground truncate">Import from Jira or upload locally</div>
                </div>
              </div>
            </button>
            
            {expandedSections.jira && (
              <div className="px-3 py-3 bg-secondary/15 border-t border-secondary space-y-3 animate-in fade-in-50 duration-200">
                <div>
                  <p className="text-xs font-semibold text-foreground">Select how to add stories</p>
                  <p className="text-xs text-muted-foreground mt-1">Choose local upload for files you have, or Jira to fetch stories directly from your project</p>
                </div>

                {/* Option 1: Upload Files */}
                <label className="cursor-pointer block">
                  <input ref={jiraChoice} type="radio" name="jira-story-source" value="files" checked={source === 'files'} disabled={busy}
                    className="sr-only peer" onChange={() => {
                      setSource('files'); setFailure(''); setMessage('')
                    }} />
                  <div className="peer-checked:ring-1 peer-checked:ring-primary rounded border peer-checked:border-primary border-secondary hover:border-primary/50 transition-all p-2.5 bg-white hover:bg-secondary/20">
                    <div className="flex items-start gap-2">
                      <div className="flex-shrink-0 mt-0.5">
                        <span className="inline-flex h-4 w-4 rounded-full border-2 border-secondary peer-checked:border-primary peer-checked:bg-primary items-center justify-center bg-white">
                          {source === 'files' && <span className="h-1.5 w-1.5 bg-white rounded-full"></span>}
                        </span>
                      </div>
                      
                      <div className="flex-1">
                        <div className="flex items-center gap-1.5">
                          <p className="font-semibold text-xs text-foreground">Upload Files</p>
                          <span className="inline-flex px-1.5 py-0.5 rounded-full bg-blue-100 text-blue-800 text-xs font-medium">Local</span>
                        </div>
                        <p className="text-xs text-muted-foreground mt-0.5">JSON, TXT, or MD files • Max 50 MB</p>
                      </div>
                    </div>

                    {source === 'files' && (
                      <div className="mt-2 pt-2 border-t border-secondary/30 animate-in fade-in-50 duration-200">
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
                  <div className="peer-checked:ring-1 peer-checked:ring-primary rounded border peer-checked:border-primary border-secondary hover:border-primary/50 transition-all p-2.5 bg-white hover:bg-secondary/20">
                    <div className="flex items-start gap-2">
                      <div className="flex-shrink-0 mt-0.5">
                        <span className="inline-flex h-4 w-4 rounded-full border-2 border-secondary peer-checked:border-primary peer-checked:bg-primary items-center justify-center bg-white">
                          {source === 'jira' && <span className="h-1.5 w-1.5 bg-white rounded-full"></span>}
                        </span>
                      </div>
                      
                      <div className="flex-1">
                        <div className="flex items-center gap-1.5">
                          <p className="font-semibold text-xs text-foreground">Fetch from Jira</p>
                          <span className="inline-flex px-1.5 py-0.5 rounded-full bg-purple-100 text-purple-800 text-xs font-medium">Connected</span>
                        </div>
                        <p className="text-xs text-muted-foreground mt-0.5">Real-time connection • Up to 20 stories</p>
                      </div>
                    </div>

                    {source === 'jira' && (
                      <div className="mt-2 pt-2 border-t border-secondary/30 space-y-2 animate-in fade-in-50 duration-200">
                        <Button type="button" variant="default" size="sm" onClick={() => setJiraOpen(true)} disabled={busy} className="w-full gap-1.5 font-semibold text-xs">
                          <Download className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>{connected ? 'Fetch Stories Now' : 'Connect to Jira Account'}</span>
                        </Button>
                        {!connected && <p className="text-xs text-muted-foreground">Authorize Jira access to proceed</p>}
                      </div>
                    )}
                  </div>
                </label>
              </div>
            )}
          </div>

        </div>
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