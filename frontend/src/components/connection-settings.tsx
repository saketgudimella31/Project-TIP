import { useRef, useState, type FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { FolderSearch, RefreshCw } from 'lucide-react'
import { Button } from './ui/button'
import { Card, CardContent, CardHeader, CardTitle } from './ui/card'
import { Input } from './ui/input'
import { Label } from './ui/label'
import { errorMessage, requirementsApi } from '../lib/requirements-api'

export function ConnectionSettings() {
  const queryClient = useQueryClient()
  const status = useQuery({
    queryKey: ['connections'],
    queryFn: requirementsApi.connections,
    refetchInterval: 10000,
  })
  const consumerKey = useRef<HTMLInputElement>(null)
  const signingSecret = useRef<HTMLInputElement>(null)
  const token = useRef<HTMLInputElement>(null)
  const jiraEmail = useRef<HTMLInputElement>(null)
  const jiraToken = useRef<HTMLInputElement>(null)
  const [project, setProject] = useState('')
  const [reference, setReference] = useState('')
  const lookupInFlight = useRef(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [failure, setFailure] = useState('')
  const statusUnavailable = status.isError || !status.data
  const unavailableStatus = status.isError ? 'Connection status unknown; refresh failed.' : 'Checking connection status...'

  async function connect(event: FormEvent, service: 'gateway' | 'qtest' | 'jira') {
    event.preventDefault()
    if (busy || statusUnavailable) return
    const key = consumerKey.current?.value ?? ''
    const secret = signingSecret.current?.value ?? ''
    const qtestToken = token.current?.value ?? ''
    const email = jiraEmail.current?.value.trim() ?? ''
    const jiraSecret = jiraToken.current?.value ?? ''
    const projectId = Number(project)
    const moduleId = status.data?.qtest_connected && status.data.qtest_project_id === projectId
      ? status.data.qtest_module_id ?? null : null
    if (service === 'qtest' && (!Number.isSafeInteger(projectId) || projectId <= 0)) {
      setFailure('Enter the numeric qTest project ID, not the application ID.')
      return
    }
    if (service === 'gateway'
      && !window.confirm('Verify AI Gateway access? This sends a small model request and may incur a charge.')) return
    setBusy(true)
    setFailure('')
    setMessage('')
    if (service === 'gateway') {
      if (consumerKey.current) consumerKey.current.value = ''
      if (signingSecret.current) signingSecret.current.value = ''
    } else if (service === 'qtest' && token.current) token.current.value = ''
    else if (service === 'jira' && jiraToken.current) jiraToken.current.value = ''
    try {
      const data = service === 'gateway'
        ? await requirementsApi.connectGateway(key, secret)
        : service === 'qtest'
          ? await requirementsApi.connectQtest(projectId, qtestToken, moduleId)
          : await requirementsApi.connectJira(email, jiraSecret)
      queryClient.setQueryData(['connections'], data)
      await queryClient.invalidateQueries({ queryKey: ['requirements-configuration'] })
      await queryClient.invalidateQueries({ queryKey: ['health'] })
      setMessage(`${service === 'gateway' ? 'AI Gateway' : service === 'qtest' ? 'qTest' : 'Jira'} connection verified.`)
    } catch (error: unknown) {
      setFailure(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  async function resolveModule() {
    if (busy || lookupInFlight.current || statusUnavailable || !status.data?.qtest_connected || !reference.trim()) return
    const projectId = project.trim() ? Number(project) : status.data.qtest_project_id
    if (!projectId || !Number.isSafeInteger(projectId) || projectId !== status.data.qtest_project_id) {
      setFailure('Connect qTest for the selected project before resolving a module.')
      return
    }
    try {
      const url = new URL(reference.trim())
      if (!['https:', 'http:'].includes(url.protocol)) throw new Error('Invalid URL protocol')
    } catch {
      setFailure('Paste a full qTest URL, not a requirement or module ID.')
      return
    }
    lookupInFlight.current = true
    setBusy(true)
    setFailure('')
    setMessage('')
    try {
      const result = await requirementsApi.resolveQtestModule(projectId, reference.trim())
      await queryClient.cancelQueries({ queryKey: ['connections'] })
      queryClient.setQueryData(['connections'], result.connection)
      setProject(String(result.project_id))
      await queryClient.invalidateQueries({ queryKey: ['requirements-configuration'] })
      await queryClient.invalidateQueries({ queryKey: ['health'] })
      setMessage(result.module_id === null ? 'Saved destination: Requirements / Project root.'
        : `Module ${result.module_id}${result.module_name ? ` (${result.module_name})` : ''} resolved and saved. No requirements were uploaded.`)
    } catch (error: unknown) {
      setFailure(errorMessage(error))
      await queryClient.invalidateQueries({ queryKey: ['connections'] })
    } finally {
      lookupInFlight.current = false
      setBusy(false)
    }
  }

  async function disconnect(service: 'gateway' | 'qtest' | 'jira') {
    if (busy || statusUnavailable) return
    setBusy(true)
    setFailure('')
    setMessage('')
    try {
      queryClient.setQueryData(['connections'], await requirementsApi.disconnect(service))
      await queryClient.invalidateQueries({ queryKey: ['requirements-configuration'] })
      await queryClient.invalidateQueries({ queryKey: ['health'] })
      setMessage('Session credentials cleared. Already-running operations may finish.')
    } catch (error: unknown) {
      setFailure(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  return <Card>
    <CardHeader>
      <CardTitle>Connect your workspace</CardTitle>
      <p className="text-sm">Connect AI Gateway to start. qTest and Jira are optional.</p>
      <p className="text-sm text-muted-foreground">
        Credentials stay in this local backend&apos;s memory until disconnected or restarted.
        They are not saved to browser storage. This workspace is single-user.
      </p>
    </CardHeader>
    <CardContent className="space-y-4">
      {status.isError && <p role="alert">Cannot refresh backend connection status. Check that the frontend and backend are running. {errorMessage(status.error)}</p>}
      {status.isError && <Button type="button" variant="outline"
        disabled={busy || status.isFetching}
        onClick={() => { void status.refetch() }}>
        <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />Retry connection status
      </Button>}
      <div className="grid gap-6 xl:grid-cols-3">
        <form aria-label="AI Gateway connection" className="space-y-3 rounded-xl border bg-background p-4" onSubmit={(event) => void connect(event, 'gateway')}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">AI Gateway</h3>
            <span className="rounded-full bg-secondary px-2.5 py-1 text-xs font-medium text-primary">Required</span>
          </div>
          <p className="text-sm" role="status">
            {statusUnavailable ? unavailableStatus : status.data?.gateway_connected ? 'Verified connection'
              : status.data?.gateway_configured ? 'Backend endpoint configured; session not verified'
                : 'Ask your administrator to configure TIP_GATEWAY_URL.'}
          </p>
          <p className="text-xs text-muted-foreground">
            Connect here once using the backend default model. Choose your analysis model and its settings
            only in the repository wizard, Step 3: Model settings.
          </p>
          <Label htmlFor="gateway-key">App consumer key</Label>
          <Input ref={consumerKey} id="gateway-key" type="password" autoComplete="off" required maxLength={4096} />
          <Label htmlFor="gateway-secret">AppConsumerSecret</Label>
          <Input ref={signingSecret} id="gateway-secret" type="password" autoComplete="off" required maxLength={4096} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy || statusUnavailable || !status.data?.gateway_configured}>Verify and connect</Button>
            {status.data?.gateway_connected && <Button type="button" variant="outline" disabled={busy || statusUnavailable}
              onClick={() => void disconnect('gateway')}>Disconnect AI Gateway</Button>}
          </div>
        </form>
        <form aria-label="qTest connection" className="space-y-3 rounded-xl border bg-background p-4" onSubmit={(event) => void connect(event, 'qtest')}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">qTest</h3>
            <span className="rounded-full bg-card px-2.5 py-1 text-xs text-muted-foreground">Optional</span>
          </div>
          <p className="text-sm" role="status">
            {statusUnavailable ? unavailableStatus : status.data?.qtest_connected ? `Authenticated for project ${status.data.qtest_project_id}`
              : status.data?.qtest_configured ? 'Backend server configured; session not verified'
                : 'Ask your administrator to configure TIP_QTEST_BASE_URL.'}
          </p>
          <Label htmlFor="qtest-project">qTest project ID</Label>
          <Input id="qtest-project" inputMode="numeric" required value={project} disabled={busy}
            onChange={(event) => setProject(event.target.value)} />
          {!statusUnavailable && status.data?.qtest_connected && <p className="text-sm">
            Saved destination: {status.data.qtest_module_id ? `module ${status.data.qtest_module_id}` : 'Requirements / Project root'}
          </p>}
          <div className="space-y-3 border-t pt-3">
            <Label htmlFor="qtest-reference">qTest URL</Label>
            <Input id="qtest-reference" type="url" value={reference} maxLength={2048} disabled={busy || statusUnavailable}
              aria-describedby="qtest-save-reminder"
              onChange={(event) => setReference(event.target.value)}
              onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); void resolveModule() } }} />
            <Button type="button" variant="outline" disabled={busy || statusUnavailable || !status.data?.qtest_connected || !reference.trim()}
              aria-describedby="qtest-save-reminder"
              onClick={() => void resolveModule()}>
              <FolderSearch className="mr-2 h-4 w-4 shrink-0" aria-hidden="true" />Resolve and save module
            </Button>
            <p id="qtest-save-reminder" className="text-xs text-muted-foreground">
              Resolve and save the module before proceeding with the qTest import.
            </p>
          </div>
          <Label htmlFor="qtest-token">qTest API token</Label>
          <Input ref={token} id="qtest-token" type="password" autoComplete="off" required maxLength={4096} />
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy || statusUnavailable || !status.data?.qtest_configured}>Verify and connect</Button>
            {status.data?.qtest_connected && <Button type="button" variant="outline" disabled={busy || statusUnavailable}
              onClick={() => void disconnect('qtest')}>Disconnect qTest</Button>}
          </div>
          <p className="text-xs text-muted-foreground">
            Your saved token is used by Import via qTest API after report review.
            Connecting alone does not create requirements or verify creation permissions.
          </p>
        </form>
        <form aria-label="Jira connection" className="space-y-3 rounded-xl border bg-background p-4" onSubmit={(event) => void connect(event, 'jira')}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">Jira</h3>
            <span className="rounded-full bg-card px-2.5 py-1 text-xs text-muted-foreground">Optional</span>
          </div>
          <p className="text-sm" role="status">
            {statusUnavailable ? unavailableStatus : status.data?.jira_connected ? 'Verified connection'
              : status.data?.jira_configured ? 'Backend server configured; session not verified'
                : 'Ask your administrator to configure TIP_JIRA_BASE_URL.'}
          </p>
          {status.data?.jira_auth_method !== 'bearer' && <>
            <Label htmlFor="jira-email">Jira email (for email/API-token authentication)</Label>
            <Input ref={jiraEmail} id="jira-email" type="email" autoComplete="off" maxLength={320}
              required={status.data?.jira_auth_method === 'basic'} />
          </>}
          <Label htmlFor="jira-token">Jira API token or personal access token</Label>
          <Input ref={jiraToken} id="jira-token" type="password" autoComplete="off" required maxLength={4096} />
          <p className="text-xs text-muted-foreground">
            {status.data?.jira_auth_method === 'basic' ? 'Email/API-token authentication is configured. '
              : status.data?.jira_auth_method === 'bearer' ? 'Bearer/PAT authentication is configured. '
                : 'Leave email blank to use a personal access token as Bearer authentication. '}
            Verification checks your Jira identity; access to individual stories is checked when imported.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy || statusUnavailable || !status.data?.jira_configured}>Verify and connect</Button>
            {status.data?.jira_connected && <Button type="button" variant="outline" disabled={busy || statusUnavailable}
              onClick={() => void disconnect('jira')}>Disconnect Jira</Button>}
          </div>
        </form>
      </div>
      {busy && <p role="status">Checking connection...</p>}
      {message && <p role="status">{message}</p>}
      {failure && <p role="alert" className="text-red-700">{failure}</p>}
    </CardContent>
  </Card>
}