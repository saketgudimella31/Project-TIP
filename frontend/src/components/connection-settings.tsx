import { useEffect, useRef, useState, type SyntheticEvent } from 'react'
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { CircleAlert, CircleCheck, KeyRound, RefreshCw, Unplug } from 'lucide-react'
import { Button } from './ui/button'
import { Input } from './ui/input'
import { Label } from './ui/label'
import { ConfirmationDialog } from './ui/dialog'
import { ErrorNotice } from './ui/error-notice'
import { errorMessage, requirementsApi } from '../lib/requirements-api'

// Keep verified secrets in volatile memory, outside query-cache data and browser storage.
const verifiedGatewayFields = new WeakMap<QueryClient, { consumerKey: string; signingSecret: string }>()

export function ConnectionSettings({
  services = ['gateway'],
  embedded = false,
  qtestDestination = true,
  onQtestDestinationPendingChange,
}: {
  services?: readonly ('gateway' | 'qtest' | 'jira')[]
  embedded?: boolean
  qtestDestination?: boolean
  onQtestDestinationPendingChange?: (pending: boolean) => void
}) {
  const queryClient = useQueryClient()
  const status = useQuery({
    queryKey: ['connections'],
    queryFn: requirementsApi.connections,
    refetchInterval: 10000,
  })
  const consumerKey = useRef<HTMLInputElement>(null)
  const signingSecret = useRef<HTMLInputElement>(null)
  const previouslyConnected = useRef(false)
  const changeGateway = useRef<HTMLButtonElement>(null)
  const previouslyEditing = useRef(false)
  const token = useRef<HTMLInputElement>(null)
  const jiraAccount = useRef<HTMLInputElement>(null)
  const jiraToken = useRef<HTMLInputElement>(null)
  const [project, setProject] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [confirmGateway, setConfirmGateway] = useState(false)
  const [editingGateway, setEditingGateway] = useState(false)
  const [message, setMessage] = useState('')
  const [failure, setFailure] = useState<{ message: string; details?: string } | null>(null)
  const statusUnavailable = status.isError || !status.data
  const jiraAuthMethod = status.data?.jira_auth_method === 'basic' ? 'basic' : 'bearer'
  const gatewayConnected = status.data?.gateway_connected
  const qtestConnected = !statusUnavailable && status.data?.qtest_connected === true
  const qtestProject = project ?? (status.data?.qtest_project_id ? String(status.data.qtest_project_id) : '')
  const unavailableStatus = status.isError ? 'Connection status unknown; refresh failed.' : 'Checking connection status...'
  const pendingDestination = busy
    || (qtestConnected && Number(qtestProject) !== status.data?.qtest_project_id)
  useEffect(() => { onQtestDestinationPendingChange?.(pendingDestination) }, [onQtestDestinationPendingChange, pendingDestination])
  useEffect(() => () => onQtestDestinationPendingChange?.(false), [onQtestDestinationPendingChange])
  useEffect(() => {
    const saved = verifiedGatewayFields.get(queryClient)
    if (gatewayConnected === false) {
      verifiedGatewayFields.delete(queryClient)
      if (saved || previouslyConnected.current) {
        if (consumerKey.current) consumerKey.current.value = ''
        if (signingSecret.current) signingSecret.current.value = ''
      }
    } else if (gatewayConnected === true) {
      if (consumerKey.current) consumerKey.current.value = saved?.consumerKey ?? ''
      if (signingSecret.current) signingSecret.current.value = saved?.signingSecret ?? ''
    }
    if (editingGateway) consumerKey.current?.focus()
    else if (previouslyEditing.current) changeGateway.current?.focus()
    previouslyEditing.current = editingGateway
    if (gatewayConnected !== undefined) previouslyConnected.current = gatewayConnected
  }, [gatewayConnected, queryClient, editingGateway])

  async function connect(event: SyntheticEvent, service: 'gateway' | 'qtest' | 'jira', confirmed = false) {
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
      setFailure({ message: 'Enter the numeric qTest project ID, not the application ID.' })
      return
    }
    if (service === 'gateway' && !confirmed) {
      setConfirmGateway(true)
      return
    }
    setBusy(true)
    setFailure(null)
    setMessage('')
    if (service === 'qtest' && token.current) token.current.value = ''
    else if (service === 'jira' && jiraToken.current) jiraToken.current.value = ''
    try {
      const data = service === 'gateway'
        ? await requirementsApi.connectGateway(key, secret)
        : service === 'qtest'
          ? await requirementsApi.connectQtest(projectId, qtestToken, moduleId)
          : await requirementsApi.connectJira(account, jiraSecret, jiraAuthMethod)
      await queryClient.cancelQueries({ queryKey: ['connections'] })
      if (service === 'gateway' && data.gateway_connected) {
        verifiedGatewayFields.set(queryClient, { consumerKey: key, signingSecret: secret })
      }
      queryClient.setQueryData(['connections'], data)
      await queryClient.invalidateQueries({ queryKey: ['requirements-configuration'] })
      await queryClient.invalidateQueries({ queryKey: ['health'] })
      setMessage(service === 'qtest' || service === 'gateway' ? '' : 'Jira connection verified.')
      if (service === 'gateway' && data.gateway_connected) setEditingGateway(false)
    } catch (error: unknown) {
      if (service === 'gateway') {
        const saved = verifiedGatewayFields.get(queryClient)
        if (consumerKey.current) consumerKey.current.value = saved?.consumerKey ?? ''
        if (signingSecret.current) signingSecret.current.value = saved?.signingSecret ?? ''
      }
      setFailure({
        message: 'The connection could not be verified. Check your credentials and project access, then try again.',
        details: errorMessage(error),
      })
    } finally {
      setBusy(false)
    }
  }

  async function disconnect(service: 'gateway' | 'qtest' | 'jira') {
    if (busy || statusUnavailable) return
    setBusy(true)
    setFailure(null)
    setMessage('')
    try {
      const data = await requirementsApi.disconnect(service)
      await queryClient.cancelQueries({ queryKey: ['connections'] })
      queryClient.setQueryData(['connections'], data)
      await queryClient.invalidateQueries({ queryKey: ['requirements-configuration'] })
      await queryClient.invalidateQueries({ queryKey: ['health'] })
      setMessage('Session credentials cleared. Already-running operations may finish.')
    } catch (error: unknown) {
      setFailure({
        message: 'Disconnection could not be confirmed. Refresh the connection status before trying again.',
        details: errorMessage(error),
      })
    } finally {
      setBusy(false)
    }
  }

  const ConnectionForm = embedded ? 'fieldset' : 'form'

  return <section aria-label={embedded ? undefined : 'Workspace connections'}
    className={embedded ? 'space-y-4' : 'space-y-5 py-2'}>
    {!embedded && <header className="space-y-2">
      <div className="flex items-center gap-3">
        <KeyRound className="h-7 w-7 shrink-0 text-primary" aria-hidden="true" />
        <h3 className="text-xl font-semibold">AI Gateway connection</h3>
      </div>
      <p className="max-w-3xl text-sm text-muted-foreground">
        {gatewayConnected && !editingGateway && !statusUnavailable
          ? 'Your session is ready. Change the connection only if you need to use different credentials.'
          : 'Connect with your App consumer key and secret. Credentials stay masked during navigation and are never saved in browser storage.'}
      </p>
    </header>}
    <div className="min-w-0 space-y-4">
      {status.isError && <ErrorNotice title="Connection status unavailable" details={errorMessage(status.error)}>
        <p>Make sure the backend is running, then retry the connection status. Your credentials will not be resent.</p>
      </ErrorNotice>}
      {status.isError && <Button type="button" variant="outline"
        disabled={busy || status.isFetching}
        onClick={() => { void status.refetch() }}>
        <RefreshCw className="mr-2 h-4 w-4" aria-hidden="true" />Retry connection status
      </Button>}
      <div className={services.length > 1 ? 'grid gap-6 xl:grid-cols-3' : 'space-y-4'}>
        {services.includes('gateway') && <ConnectionForm aria-label="AI Gateway connection" className="min-w-0 space-y-5" onSubmit={(event) => void connect(event, 'gateway')}
          onKeyDown={(event) => { if (embedded && event.key === 'Enter' && event.target instanceof HTMLInputElement) void connect(event, 'gateway') }}>
          {(embedded || services.length > 1 || statusUnavailable || !gatewayConnected) && <div className="flex flex-wrap items-center justify-between gap-3">
            {(embedded || services.length > 1) && <h3 className="font-semibold">AI Gateway</h3>}
            {(statusUnavailable || !status.data?.gateway_connected) && <p className="text-base text-muted-foreground" role="status">
              {statusUnavailable ? unavailableStatus
                : status.data?.gateway_configured ? 'Backend endpoint configured; session not verified'
                  : 'Ask your administrator to configure TIP_GATEWAY_URL.'}
            </p>}
            {!gatewayConnected && <span className="rounded-full bg-secondary px-2.5 py-1 text-xs font-medium text-primary">Required</span>}
          </div>}
          {gatewayConnected && !editingGateway && !statusUnavailable && <p role="status" className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm font-medium text-emerald-800">
            <CircleCheck className="h-5 w-5 shrink-0" aria-hidden="true" />AI Gateway connected for this session
          </p>}
          <div className="credential-grid" hidden={Boolean(gatewayConnected) && !editingGateway}>
            <div className="field-group">
              <Label htmlFor="gateway-key">App consumer key</Label>
              <Input ref={consumerKey} id="gateway-key" className="min-h-12" type="password" autoComplete="off"
                disabled={busy || statusUnavailable} required maxLength={4096} />
            </div>
            <div className="field-group">
              <Label htmlFor="gateway-secret">AppConsumerSecret</Label>
              <Input ref={signingSecret} id="gateway-secret" className="min-h-12" type="password" autoComplete="off"
                disabled={busy || statusUnavailable} required maxLength={4096} />
            </div>
          </div>
          <div className="flex flex-wrap gap-3">
            {(!gatewayConnected || editingGateway) && <Button type={embedded ? 'button' : 'submit'}
              variant={gatewayConnected ? 'outline' : 'default'} onClick={embedded ? (event) => void connect(event, 'gateway') : undefined}
              className="min-h-12 px-5" disabled={busy || statusUnavailable || !status.data?.gateway_configured}>
              <KeyRound className="mr-2 h-5 w-5" aria-hidden="true" />Verify and connect
            </Button>}
            {gatewayConnected && (editingGateway
              ? <Button type="button" variant="ghost" disabled={busy} onClick={() => { setEditingGateway(false); setFailure(null) }}>Cancel changes</Button>
              : <Button ref={changeGateway} type="button" variant="outline" disabled={busy || statusUnavailable}
                onClick={() => { setEditingGateway(true); setFailure(null); setMessage('') }}>Change connection</Button>)}
            {status.data?.gateway_connected && <Button type="button" variant="outline" disabled={busy || statusUnavailable}
              className="min-h-12 px-5" onClick={() => void disconnect('gateway')}>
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
                <Input ref={token} id="qtest-token" type="password" autoComplete="off" required maxLength={4096}
                  aria-describedby="qtest-token-help" disabled={busy || statusUnavailable} />
                <p id="qtest-token-help" className="text-xs text-muted-foreground">The token field clears after verification; your connection stays active.</p>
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
          {qtestDestination && qtestConnected && (
            <p className="text-xs text-muted-foreground">
              Each new report creates a root-level qTest folder named after its Target application. Retries reuse the report&apos;s original folder.
            </p>
          )}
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
                : 'Restart the backend to load the preconfigured Jira server.'}</span>
          </p>
          {status.data?.jira_base_url && <p className="break-all text-xs text-muted-foreground">
            Jira server: {status.data.jira_base_url}
          </p>}
          <div className="credential-grid">
            <div className="field-group">
              <Label htmlFor="jira-account">Jira service-account name</Label>
              <Input ref={jiraAccount} id="jira-account" type="text" autoComplete="off" maxLength={320}
                required aria-describedby="jira-auth-help"
                disabled={busy || statusUnavailable} />
            </div>
            <div className="field-group">
              <Label htmlFor="jira-token">{jiraAuthMethod === 'basic' ? 'Jira API token' : 'Jira bearer token'}</Label>
              <Input ref={jiraToken} id="jira-token" type="password" autoComplete="off" required maxLength={4096}
                disabled={busy || statusUnavailable} />
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type={embedded ? 'button' : 'submit'} onClick={embedded ? (event) => void connect(event, 'jira') : undefined}
              disabled={busy || statusUnavailable}>
              <KeyRound className="mr-2 h-4 w-4" aria-hidden="true" />Verify and connect
            </Button>
            {status.data?.jira_connected && <Button type="button" variant="outline" disabled={busy || statusUnavailable}
              onClick={() => void disconnect('jira')}><Unplug className="mr-2 h-4 w-4" aria-hidden="true" />Disconnect Jira</Button>}
          </div>
          <p id="jira-auth-help" className="text-xs text-muted-foreground">
            {jiraAuthMethod === 'basic' ? 'Service-account username/token authentication is configured.'
              : 'The Bearer token authenticates your service account. Credentials stay in memory for this session.'}
          </p>
        </ConnectionForm>}
      </div>
      {busy && <p role="status" className="text-sm text-muted-foreground">Checking connection...</p>}
      {message && <p role="status" className="break-words text-sm text-emerald-700">{message}</p>}
      {failure && <ErrorNotice title="Connection action failed" details={failure.details}><p>{failure.message}</p></ErrorNotice>}
    </div>
    <ConfirmationDialog
      open={confirmGateway}
      onOpenChange={setConfirmGateway}
      title="Verify AI Gateway access?"
      description="This sends a small model request and may incur a charge."
      confirmLabel="Verify and connect"
      onConfirm={(event) => { void connect(event, 'gateway', true) }}
    />
  </section>
}
