import { useRef, useState, type SyntheticEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, FolderSearch, KeyRound, RefreshCw, Unplug } from 'lucide-react'
import { Button } from './ui/button'
import { Input } from './ui/input'
import { Label } from './ui/label'
import { errorMessage, requirementsApi } from '../lib/requirements-api'

export function ConnectionSettings({
  services = ['gateway'],
  embedded = false,
  qtestDestination = true,
}: {
  services?: readonly ('gateway' | 'qtest' | 'jira')[]
  embedded?: boolean
  qtestDestination?: boolean
}) {
  const queryClient = useQueryClient()
  const status = useQuery({
    queryKey: ['connections'],
    queryFn: requirementsApi.connections,
    refetchInterval: 10000,
  })
  const consumerKey = useRef<HTMLInputElement>(null)
  const signingSecret = useRef<HTMLInputElement>(null)
  const token = useRef<HTMLInputElement>(null)
  const jiraAccount = useRef<HTMLInputElement>(null)
  const jiraToken = useRef<HTMLInputElement>(null)
  const [project, setProject] = useState<string | null>(null)
  const [reference, setReference] = useState('')
  const lookupInFlight = useRef(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [failure, setFailure] = useState('')
  const statusUnavailable = status.isError || !status.data
  const qtestConnected = !statusUnavailable && status.data?.qtest_connected === true
  const qtestProject = project ?? (status.data?.qtest_project_id ? String(status.data.qtest_project_id) : '')
  const unavailableStatus = status.isError ? 'Connection status unknown; refresh failed.' : 'Checking connection status...'

  async function connect(event: SyntheticEvent, service: 'gateway' | 'qtest' | 'jira') {
    event.preventDefault()
    event.stopPropagation()
    if (busy || statusUnavailable) return
    const fields = service === 'gateway' ? [consumerKey.current, signingSecret.current]
      : service === 'jira' ? [jiraAccount.current, jiraToken.current] : [token.current]
    if (fields.some((field) => field && !field.reportValidity())) return
    const key = consumerKey.current?.value ?? ''
    const secret = signingSecret.current?.value ?? ''
    const qtestToken = token.current?.value ?? ''
    const account = jiraAccount.current?.value.trim() ?? ''
    const jiraSecret = jiraToken.current?.value ?? ''
    const projectId = Number(qtestProject)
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
          : await requirementsApi.connectJira(account, jiraSecret)
          await queryClient.cancelQueries({ queryKey: ['connections'] })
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
    const projectId = qtestProject.trim() ? Number(qtestProject) : status.data.qtest_project_id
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
      setMessage('qTest destination updated.')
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
      const data = await requirementsApi.disconnect(service)
      await queryClient.cancelQueries({ queryKey: ['connections'] })
      queryClient.setQueryData(['connections'], data)
      await queryClient.invalidateQueries({ queryKey: ['requirements-configuration'] })
      await queryClient.invalidateQueries({ queryKey: ['health'] })
      setMessage('Session credentials cleared. Already-running operations may finish.')
    } catch (error: unknown) {
      setFailure(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  const ConnectionForm = embedded ? 'fieldset' : 'form'

  return <section aria-label={embedded ? undefined : 'Workspace connections'}
    className={embedded ? 'space-y-4' : 'space-y-7 py-2'}>
    {!embedded && <header className="flex flex-wrap items-start justify-between gap-5">
      <div className="flex items-center gap-3">
        <KeyRound className="h-7 w-7 shrink-0 text-primary" aria-hidden="true" />
        <h3 className="text-2xl font-semibold">AI Gateway connection</h3>
      </div>
      <p className="max-w-xl text-base text-muted-foreground">
        Session-only credentials, cleared on disconnect or restart.
        Never saved in browser storage.
      </p>
    </header>}
    <div className="min-w-0 space-y-4">
      {status.isError && <p role="alert">Cannot refresh backend connection status. Check that the frontend and backend are running. {errorMessage(status.error)}</p>}
      {status.isError && <Button type="button" variant="outline"
        disabled={busy || status.isFetching}
        onClick={() => { void status.refetch() }}>
        <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />Retry connection status
      </Button>}
      <div className={services.length > 1 ? 'grid gap-6 xl:grid-cols-3' : 'space-y-4'}>
        {services.includes('gateway') && <ConnectionForm aria-label="AI Gateway connection" className="min-w-0 space-y-6" onSubmit={(event) => void connect(event, 'gateway')}
          onKeyDown={(event) => { if (embedded && event.key === 'Enter' && event.target instanceof HTMLInputElement) void connect(event, 'gateway') }}>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-4">
            {(embedded || services.length > 1) && <h3 className="font-semibold">AI Gateway</h3>}
            <p className={`flex flex-wrap items-center gap-2 text-base ${!statusUnavailable && status.data?.gateway_connected ? 'text-emerald-700' : 'text-muted-foreground'}`} role="status">
              {!statusUnavailable && status.data?.gateway_connected && <CircleCheck className="h-5 w-5 shrink-0" aria-hidden="true" />}
              {statusUnavailable ? unavailableStatus : status.data?.gateway_connected ? 'Verified connection'
                : status.data?.gateway_configured ? 'Backend endpoint configured; session not verified'
                  : 'Ask your administrator to configure TIP_GATEWAY_URL.'}
            </p>
            <span className="rounded-full bg-secondary px-2.5 py-1 text-xs font-medium text-primary">Required</span>
          </div>
          <div className="credential-grid py-2">
            <div className="field-group">
              <Label htmlFor="gateway-key" className="text-base">App consumer key</Label>
              <Input ref={consumerKey} id="gateway-key" className="min-h-13 text-base" type="password" autoComplete="off" required maxLength={4096} />
            </div>
            <div className="field-group">
              <Label htmlFor="gateway-secret" className="text-base">AppConsumerSecret</Label>
              <Input ref={signingSecret} id="gateway-secret" className="min-h-13 text-base" type="password" autoComplete="off" required maxLength={4096} />
            </div>
          </div>
          <div className="flex flex-wrap gap-4">
            <Button type={embedded ? 'button' : 'submit'} onClick={embedded ? (event) => void connect(event, 'gateway') : undefined}
              className="min-h-12 px-6 text-base" disabled={busy || statusUnavailable || !status.data?.gateway_configured}>
              <KeyRound className="mr-2 h-5 w-5" aria-hidden="true" />Verify and connect
            </Button>
            {status.data?.gateway_connected && <Button type="button" variant="outline" disabled={busy || statusUnavailable}
              className="min-h-12 px-6 text-base" onClick={() => void disconnect('gateway')}>
              <Unplug className="mr-2 h-5 w-5" aria-hidden="true" />Disconnect AI Gateway
            </Button>}
          </div>
        </ConnectionForm>}
        {services.includes('qtest') && <ConnectionForm aria-label="qTest connection" className="min-w-0 space-y-6" onSubmit={(event) => void connect(event, 'qtest')}
          onKeyDown={(event) => { if (embedded && event.key === 'Enter' && !event.defaultPrevented && event.target instanceof HTMLInputElement) void connect(event, 'qtest') }}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            {!embedded && <h3 className="font-semibold">qTest</h3>}
            <p className={`flex flex-wrap items-center gap-2 text-sm ${qtestConnected ? 'font-medium text-emerald-700' : 'text-muted-foreground'}`} role="status">
              {qtestConnected && <CircleCheck className="h-5 w-5 shrink-0" aria-hidden="true" />}
              {statusUnavailable ? unavailableStatus : qtestConnected ? 'Connected'
                : status.data?.qtest_configured ? 'Not connected'
                  : 'Ask your administrator to configure TIP_QTEST_BASE_URL.'}
              {qtestConnected && <>{' '}<span className="font-normal text-muted-foreground">Project {status.data?.qtest_project_id}</span></>}
            </p>
          </div>
          <div className="space-y-5">
            <div className="grid items-start gap-5 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
              <div className="space-y-2">
                <Label htmlFor="qtest-project">qTest project ID</Label>
                <Input id="qtest-project" inputMode="numeric" required value={qtestProject} disabled={busy || statusUnavailable}
                  onChange={(event) => setProject(event.target.value)} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="qtest-token">qTest API token</Label>
                <Input ref={token} id="qtest-token" type="password" autoComplete="off" required maxLength={4096} disabled={busy || statusUnavailable} />
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <Button type={embedded ? 'button' : 'submit'} onClick={embedded ? (event) => void connect(event, 'qtest') : undefined}
                disabled={busy || statusUnavailable || !status.data?.qtest_configured}>
                <KeyRound className="mr-2 h-4 w-4 shrink-0" aria-hidden="true" />Verify and connect
              </Button>
              {qtestConnected && <Button type="button" variant="outline" disabled={busy || statusUnavailable}
                onClick={() => void disconnect('qtest')}>
                <Unplug className="mr-2 h-4 w-4 shrink-0" aria-hidden="true" />Disconnect qTest
              </Button>}
            </div>
          </div>
          {qtestDestination && <section aria-label="qTest upload destination" className="space-y-3 border-t pt-5">
            <div className="space-y-2">
              <Label htmlFor="qtest-reference">qTest URL</Label>
              <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
                <Input id="qtest-reference" type="url" value={reference} maxLength={2048} disabled={busy || statusUnavailable || !qtestConnected}
                  aria-describedby="qtest-save-reminder"
                  onChange={(event) => setReference(event.target.value)}
                  onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); void resolveModule() } }} />
                <Button type="button" variant="outline" disabled={busy || statusUnavailable || !qtestConnected || !reference.trim()}
                  aria-describedby="qtest-save-reminder" onClick={() => void resolveModule()}>
                  <FolderSearch className="mr-2 h-4 w-4 shrink-0" aria-hidden="true" />Resolve and save module
                </Button>
              </div>
            </div>
            <p id="qtest-save-reminder" className="text-xs text-muted-foreground">
              {qtestConnected ? 'Saving a destination does not upload requirements.' : 'Connect qTest to choose a destination.'}
            </p>
          </section>}
        </ConnectionForm>}
        {services.includes('jira') && <ConnectionForm aria-label="Jira connection" className="min-w-0 space-y-4" onSubmit={(event) => void connect(event, 'jira')}
          onKeyDown={(event) => { if (embedded && event.key === 'Enter' && event.target instanceof HTMLInputElement) void connect(event, 'jira') }}>
          {!embedded && <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold">Jira</h3>
            <span className="rounded-full bg-card px-2.5 py-1 text-xs text-muted-foreground">Optional</span>
          </div>}
          <p className={`flex items-start gap-2 text-sm ${!statusUnavailable && !status.data?.jira_configured ? 'text-amber-800' : 'text-muted-foreground'}`} role="status">
            {!statusUnavailable && !status.data?.jira_configured && <CircleAlert className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />}
            {!statusUnavailable && status.data?.jira_connected && <CircleCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" aria-hidden="true" />}
            <span>{statusUnavailable ? unavailableStatus : status.data?.jira_connected ? 'Verified connection'
              : status.data?.jira_configured ? 'Ready to connect'
                : 'Jira server not configured. Set TIP_JIRA_BASE_URL.'}</span>
          </p>
          <div className="credential-grid">
            {status.data?.jira_auth_method !== 'bearer' && <div className="field-group">
              <Label htmlFor="jira-account">Jira service-account name</Label>
              <Input ref={jiraAccount} id="jira-account" type="text" autoComplete="off" maxLength={320}
                required={status.data?.jira_auth_method === 'basic'} aria-describedby="jira-auth-help"
                disabled={busy || statusUnavailable || !status.data?.jira_configured} />
            </div>}
            <div className="field-group">
              <Label htmlFor="jira-token">Jira API token or personal access token</Label>
              <Input ref={jiraToken} id="jira-token" type="password" autoComplete="off" required maxLength={4096}
                disabled={busy || statusUnavailable || !status.data?.jira_configured} />
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type={embedded ? 'button' : 'submit'} onClick={embedded ? (event) => void connect(event, 'jira') : undefined}
              disabled={busy || statusUnavailable || !status.data?.jira_configured}>
              <KeyRound className="mr-2 h-4 w-4" aria-hidden="true" />Verify and connect
            </Button>
            {status.data?.jira_connected && <Button type="button" variant="outline" disabled={busy || statusUnavailable}
              onClick={() => void disconnect('jira')}><Unplug className="mr-2 h-4 w-4" aria-hidden="true" />Disconnect Jira</Button>}
          </div>
          <p id="jira-auth-help" className="text-xs text-muted-foreground">
            {status.data?.jira_auth_method === 'basic' ? 'Service-account username/token authentication is configured.'
              : status.data?.jira_auth_method === 'bearer' ? 'Bearer/PAT authentication is configured.'
                : 'Account name is optional for Bearer/PAT authentication.'}
          </p>
        </ConnectionForm>}
      </div>
      {busy && <p role="status" className="text-sm text-muted-foreground">Checking connection...</p>}
      {message && <p role="status" className="break-words text-sm text-emerald-700">{message}</p>}
      {failure && <p role="alert" className="break-words text-sm text-red-700">{failure}</p>}
    </div>
  </section>
}