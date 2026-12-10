import { useRef, type ReactNode } from 'react'
import { FileCheck2, Upload, X, type LucideIcon } from 'lucide-react'
import { Button } from './ui/button'
import { formatBytes } from '../lib/utils'

interface FileUploadProps {
  id: string
  title: string
  inputLabel?: string
  action: string
  formats?: string
  guidance?: string
  maxFileBytes?: number
  accept?: string
  folder?: boolean
  compact?: boolean
  showUpload?: boolean
  ribbonMode?: boolean
  children?: ReactNode
  files: File[]
  icon: LucideIcon
  onChange: (files: File[]) => void
}

export function FileUpload({
  id, title, inputLabel, action, formats, guidance, maxFileBytes, accept, folder, compact = false, showUpload = true, ribbonMode = false, children, files, icon: Icon, onChange,
}: FileUploadProps) {
  const input = useRef<HTMLInputElement>(null)
  const accessibleName = inputLabel ?? title
  
  if (ribbonMode) {
    return (
      <div className="flex items-center gap-2">
        <input
          ref={input}
          id={id}
          className="hidden"
          type="file"
          aria-label={accessibleName}
          multiple
          accept={accept}
          {...(folder ? { webkitdirectory: '', directory: '' } : {})}
          onChange={(event) => {
            onChange(Array.from(event.target.files ?? []))
            event.target.value = ''
          }}
        />
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-7 gap-1.5 px-2"
          onClick={() => input.current?.click()}
        >
          <Upload className="h-3 w-3" aria-hidden="true" />
          <span className="text-xs">{action}</span>
        </Button>
        {files.length > 0 && (
          <div className="inline-flex items-center gap-1">
            <FileCheck2 className="h-3 w-3 text-green-600" aria-hidden="true" />
            <span className="text-xs text-green-600 font-medium">{files.length} file{files.length !== 1 ? 's' : ''}</span>
            <button
              type="button"
              className="ml-1 text-muted-foreground hover:text-destructive"
              aria-label={`Clear ${accessibleName.toLowerCase()}`}
              onClick={() => onChange([])}
            >
              <X className="h-3 w-3" aria-hidden="true" />
            </button>
          </div>
        )}
      </div>
    )
  }

  return (
    <section className={`rounded-lg border border-dashed bg-background ${compact ? 'p-3' : 'p-4'}`}>
      <div className={compact ? 'flex flex-wrap items-center justify-between gap-3' : ''}>
        <div className={`flex items-center gap-3 ${compact ? '' : 'mb-4'}`}>
          <span className="shrink-0 rounded-lg bg-secondary p-2 text-primary">
            <Icon className="h-5 w-5" aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <h4 className="font-semibold">{title}</h4>
            {formats && <p className="mt-1 text-xs text-muted-foreground">{formats}</p>}
          </div>
        </div>
        {showUpload && <input
          ref={input}
          id={id}
          className="hidden"
          type="file"
          aria-label={accessibleName}
          multiple
          accept={accept}
          {...(folder ? { webkitdirectory: '', directory: '' } : {})}
          onChange={(event) => {
            onChange(Array.from(event.target.files ?? []))
            event.target.value = ''
          }}
        />}
        {showUpload && <Button
          type="button"
          variant="outline"
          size={compact ? 'sm' : 'default'}
          className={`${compact ? '' : 'w-full'} bg-card`}
          onClick={() => input.current?.click()}
        >
          <Upload className="mr-2 h-4 w-4" aria-hidden="true" />{action}
        </Button>}
      </div>
      {guidance && <p className="mt-3 text-sm text-muted-foreground">{guidance}</p>}
      {maxFileBytes !== undefined && <p className="mt-2 text-xs text-muted-foreground">Maximum {formatBytes(maxFileBytes)} per file.</p>}
      {children && <div className="mt-4">{children}</div>}
      {files.length > 0 && (
        <div className="mt-3 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <p role="status" className="flex items-center gap-2 text-sm text-green-800">
              <FileCheck2 className="h-4 w-4" aria-hidden="true" />
              {files.length} {files.length === 1 ? 'file' : 'files'} / {formatBytes(files.reduce((total, file) => total + file.size, 0))}
            </p>
            <Button type="button" variant="ghost" size="sm"
              aria-label={`Clear ${accessibleName.toLowerCase()}`} onClick={() => onChange([])}>
              <X className="mr-1 h-4 w-4" aria-hidden="true" />Clear
            </Button>
          </div>
          <ul className="max-h-32 space-y-1 overflow-y-auto text-xs text-slate-700" aria-label={`${accessibleName} files`}>
            {files.map((file, index) => (
              <li className="break-all" key={`${file.webkitRelativePath || file.name}-${index}`}>
                {file.webkitRelativePath || file.name}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}