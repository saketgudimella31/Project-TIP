/** Compatibility component for callers still importing QTestDestination.
 * Folder selection and creation are now managed server-side on confirmed upload.
 */
export function QTestDestination({ projectId }: {
  projectId: number
  moduleId: number | null
  revision?: number
  disabled: boolean
  onBusyChange: (busy: boolean) => void
  onPendingChange: (pending: boolean) => void
}) {
  return <p className="text-xs text-muted-foreground" role="note">
    qTest project {projectId}: each new report creates a folder named after its Target application directly under Requirements. Retries reuse the original folder.
  </p>
}
