import { useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, Files, FileText, Sheet, ChevronDown, X } from 'lucide-react'
import { ConnectionSettings } from './connection-settings'
import { FileUpload } from './file-upload'
import { Button } from './ui/button'
import { Input } from './ui/input'
import { Label } from './ui/label'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from './ui/dialog'
import { errorMessage, requirementsApi, type Uploads } from '../lib/requirements-api'

type EvidenceType = 'design' | 'requirements' | 'jira'

export function SupportingEvidence({ uploads, onChange, onBusyChange, maxFileBytes }: {
  uploads: Uploads
  onChange: (update: (current: Uploads) => Uploads) => void
  onBusyChange: (busy: boolean) => void
  maxFileBytes?: number
}) {
  const [expandedTypes, setExpandedTypes] = useState<Set<EvidenceType>>(new Set())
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

  const evidenceOptions = [
    { id: 'design', label: 'Design Documents', description: 'Architecture, diagrams, mockups' },
    { id: 'requirements', label: 'Requirements', description: 'Business specs, acceptance criteria' },
    { id: 'jira', label: 'Jira Stories', description: 'Import from Jira or upload locally' },
  ] as const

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

  return <div aria-label="Supporting evidence inputs" className="space-y-4">
    <div className="space-y-4">

      {/* Evidence Type Selector */}
      <div className="space-y-2">
        {evidenceOptions.map((option) => {
          const isExpanded = expandedTypes.has(option.id as EvidenceType)
          return (
          <button
            key={option.id}
            type="button"
            onClick={() => {
              const newExpanded = new Set(expandedTypes)
              if (isExpanded) {
                newExpanded.delete(option.id as EvidenceType)
              } else {
                newExpanded.add(option.id as EvidenceType)
              }
              setExpandedTypes(newExpanded)
            }}
            className="w-full text-left"
          >
            <div className={`border rounded-lg p-3 transition-all ${
              isExpanded
                ? 'border-primary bg-primary/5'
                : 'border-secondary bg-white hover:bg-secondary/20'
            }`}>
              <div className="flex items-start justify-between gap-2">
                <div className="flex-1">
                  <p className="text-sm font-semibold text-foreground">{option.label}</p>
                  <p className="text-xs text-muted-foreground mt-1">{option.description}</p>
                </div>
                <ChevronDown className={`h-4 w-4 text-muted-foreground flex-shrink-0 transition-transform ${
                  isExpanded ? 'rotate-90' : ''
                }`} />
              </div>
            </div>
          </button>
            )
        })}
      </div>

      {/* Upload Panels - Show all expanded types */}
      {expandedTypes.size > 0 && (
          <div className="mt-4 space-y-4">
          {/* Design Documents Upload */}
            {expandedTypes.has('design') && (
              <div className="p-4 border border-primary rounded-lg bg-primary/5 space-y-4 animate-in fade-in-50 duration-200">
                <div className="flex items-center justify-between">
                  <h5 className="text-sm font-semibold text-foreground">Design Documents</h5>
                  <button
                    onClick={() => {
                      const newExpanded = new Set(expandedTypes)
                      newExpanded.delete('design')
                      setExpandedTypes(newExpanded)
                    }}
                    className="text-muted-foreground hover:text-foreground transition-colors"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
                <FileUpload
                  id="design-files"
                  title=""
                  inputLabel="Design documents"
                  action="Upload Design Documents"
                  compact={false}
                  formats=""
                  maxFileBytes={maxFileBytes}
                  accept=".docx,.pdf,.txt,.md"
                  icon={FileText}
                  files={uploads.design_files}
                  onChange={(files) => onChange((current) => ({ ...current, design_files: files }))}
                  ribbonMode={false}
                />
              </div>
            )}

            {/* Requirements Upload */}
          {expandedTypes.has('requirements') && (
            <div className="p-4 border border-primary rounded-lg bg-primary/5 space-y-4 animate-in fade-in-50 duration-200">
              <div className="flex items-center justify-between">
                <h5 className="text-sm font-semibold text-foreground">Requirements</h5>
                <button
                  onClick={() => {
                    const newExpanded = new Set(expandedTypes)
                    newExpanded.delete('requirements')
                    setExpandedTypes(newExpanded)
                  }}
                  className="text-muted-foreground hover:text-foreground transition-colors"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="space-y-3">
                <div className="bg-white rounded p-3 border border-secondary/50">
                  <p className="text-xs font-medium text-muted-foreground mb-2">Supported formats</p>
                  <p className="text-xs text-muted-foreground">XLSX, XLS, TXT, MD - Max 50 MB per file</p>
                  <p className="text-xs text-muted-foreground mt-2">Business requirements, acceptance criteria, feature specifications, and requirement matrices</p>
                  <div className="flex flex-wrap gap-1 mt-3">
                    <span className="inline-block px-2 py-1 rounded text-xs font-medium bg-blue-100 text-blue-800">Specifications</span>
                    <span className="inline-block px-2 py-1 rounded text-xs font-medium bg-amber-100 text-amber-800">Business Rules</span>
                    <span className="inline-block px-2 py-1 rounded text-xs font-medium bg-teal-100 text-teal-800">Acceptance Tests</span>
                  </div>
                </div>
                <FileUpload
                  id="requirements-files"
                  title=""
                  inputLabel="Requirements"
                  action="Upload Requirements"
                  compact={false}
                  formats=""
                  maxFileBytes={maxFileBytes}
                  accept=".xlsx,.xls,.txt,.md"
                  icon={Sheet}
                  files={uploads.requirements_files}
                  onChange={(files) => onChange((current) => ({ ...current, requirements_files: files }))}
                  ribbonMode={false}
                />
              </div>
            </div>
          )}

          {/* Jira Stories Upload */}
          {expandedTypes.has('jira') && (
            <div className="p-4 border border-primary rounded-lg bg-primary/5 space-y-4 animate-in fade-in-50 duration-200">
              <div className="flex items-center justify-between">
                <h5 className="text-sm font-semibold text-foreground">Jira Stories</h5>
                <button
                  onClick={() => {
                    const newExpanded = new Set(expandedTypes)
                    newExpanded.delete('jira')
                    setExpandedTypes(newExpanded)
                  }}
                  className="text-muted-foreground hover:text-foreground transition-colors"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
              <div className="space-y-3">
                {/* Upload Files Option */}
                <label className="cursor-pointer">
                  <input
                    type="radio"
                    name="jira-source"
                    value="files"
                    checked={source === 'files'}
                    disabled={busy}
                    className="sr-only peer"
                    onChange={() => {
                      setSource('files')
                      setFailure('')
                      setMessage('')
                    }}
                  />
                  <div className="border-2 rounded-lg p-3 transition-all peer-checked:border-primary peer-checked:bg-primary/5 border-secondary hover:border-primary/50">
                    <div className="flex items-start gap-2">
                      <div className="flex-shrink-0 mt-1">
                        <span className="inline-flex h-4 w-4 rounded-full border-2 border-secondary peer-checked:border-primary peer-checked:bg-primary items-center justify-center bg-white">
                          {source === 'files' && <span className="h-1.5 w-1.5 bg-white rounded-full"></span>}
                        </span>
                      </div>
                      <div className="flex-1">
                        <p className="text-sm font-semibold text-foreground">Upload Files</p>
                        <p className="text-xs text-muted-foreground mt-1">JSON, TXT, MD files from your computer (Max 50 MB)</p>
                      </div>
                    </div>
                    {source === 'files' && (
                      <div className="mt-3 pt-3 border-t border-secondary/30 animate-in fade-in-50 duration-200">
                        <FileUpload
                          id="story-files"
                          title=""
                          inputLabel="Jira stories"
                          action="Upload Jira Files"
                          compact={false}
                          formats=""
                          maxFileBytes={maxFileBytes}
                          accept=".json,.txt,.md"
                          icon={Files}
                          files={uploads.story_files}
                          onChange={(files) => onChange((current) => ({ ...current, story_files: files }))}
                          ribbonMode={false}
                        />
                      </div>
                    )}
                  </div>
                </label>

                {/* Fetch from Jira Option */}
                <label className="cursor-pointer">
                  <input
                    type="radio"
                    name="jira-source"
                    value="jira"
                    checked={source === 'jira'}
                    disabled={busy}
                    className="sr-only peer"
                    onChange={() => {
                      setSource('jira')
                      setFailure('')
                      setMessage('')
                    }}
                  />
                  <div className="border-2 rounded-lg p-3 transition-all peer-checked:border-primary peer-checked:bg-primary/5 border-secondary hover:border-primary/50">
                    <div className="flex items-start gap-2">
                      <div className="flex-shrink-0 mt-1">
                        <span className="inline-flex h-4 w-4 rounded-full border-2 border-secondary peer-checked:border-primary peer-checked:bg-primary items-center justify-center bg-white">
                          {source === 'jira' && <span className="h-1.5 w-1.5 bg-white rounded-full"></span>}
                        </span>
                      </div>
                      <div className="flex-1">
                        <p className="text-sm font-semibold text-foreground">Fetch from Jira</p>
                        <p className="text-xs text-muted-foreground mt-1">Real-time connection to your Jira project (Up to 20 stories)</p>
                      </div>
                    </div>
                    {source === 'jira' && (
                      <div className="mt-3 pt-3 border-t border-secondary/30 space-y-2 animate-in fade-in-50 duration-200">
                        <Button
                          type="button"
                          variant="default"
                          size="sm"
                          onClick={() => setJiraOpen(true)}
                          disabled={busy}
                          className="w-full gap-2"
                        >
                          <Download className="h-4 w-4" />
                          {connected ? 'Fetch Stories Now' : 'Connect to Jira Account'}
                        </Button>
                        {!connected && <p className="text-xs text-muted-foreground">Authorize Jira access to proceed</p>}
                      </div>
                    )}
                  </div>
                </label>
              </div>
            </div>
          )}

          {/* Error and Success Messages */}
          {failure && !jiraOpen && <p className="text-xs text-destructive break-words">{failure}</p>}
          {message && <p className="text-xs text-green-600 break-words">{message}</p>}
        </div>
      )}

      {/* Jira Dialog */}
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
              <Input
                id="evidence-identifiers"
                value={identifiers}
                maxLength={1000}
                disabled={busy}
                placeholder="TIP-123, TIP-456"
                onChange={(event) => setIdentifiers(event.target.value)}
                onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); void fetchEvidence() } }}
              />
              <Button type="button" disabled={busy || !connected || !identifiers.trim()} onClick={() => void fetchEvidence()}>
                <Download className="mr-2 h-4 w-4 shrink-0" />
                {busy ? 'Fetching...' : 'Fetch'}
              </Button>
            </div>
          </div>
          {failure && <p role="alert" className="mt-4 break-words text-destructive">{failure}</p>}
        </DialogContent>
      </Dialog>
    </div>
  </div>
}
