import type { ReactNode } from 'react'
import { CircleAlert } from 'lucide-react'

export function ErrorNotice({ title, children, details, id, variant = 'error' }: {
  title: string
  children: ReactNode
  details?: string
  id?: string
  variant?: 'error' | 'warning'
}) {
  return <div id={id} role="alert" className={`flex items-start gap-3 rounded-lg border p-4 text-sm ${
    variant === 'warning' ? 'border-amber-200 bg-amber-50 text-amber-950' : 'border-red-200 bg-red-50 text-red-800'
  }`}>
    <CircleAlert className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
    <div className="min-w-0 flex-1 space-y-2">
      <p className="font-semibold">{title}</p>
      {children}
      {details && <details>
        <summary className="w-fit cursor-pointer font-medium underline underline-offset-2">Technical details</summary>
        <pre className="mt-2 whitespace-pre-wrap break-all text-xs">{details}</pre>
      </details>}
    </div>
  </div>
}
