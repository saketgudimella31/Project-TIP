import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { AxiosError } from 'axios'
import { requirementsApi } from '../lib/requirements-api'
import { DocumentDownload } from './document-download'

vi.mock('../lib/requirements-api', () => ({
  requirementsApi: {
    download: vi.fn(),
    uploadQtest: vi.fn(),
    checkQtestAccess: vi.fn(),
    prepareQtestBrowserImport: vi.fn(),
    openQtestBrowser: vi.fn(),
    uploadQtestNative: vi.fn(),
    documentUrl: (id: string) => `/api/v1/tasks/${id}/document`,
    qtestUrl: (id: string) => `/api/v1/tasks/${id}/qtest-xlsx`,
    artifactsUrl: (id: string) => `/api/v1/tasks/${id}/artifacts.zip`,
    analysisUrl: (id: string) => `/api/v1/tasks/${id}/analysis`,
  },
  errorMessage: (error: Error) => error.message,
}))

const report = {
  taskId: 'task-1', projectName: 'Payments', connectedProjectId: 232,
  connectedModuleId: 42, requirementCount: 5, qtestStep: true,
  applications: [{ label: 'Payments', value: '71' }],
}

beforeEach(() => {
  vi.resetAllMocks()
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  vi.mocked(requirementsApi.uploadQtest).mockResolvedValue({
    success: true, message: 'All 5 requirements are uploaded.',
    created: Array.from({ length: 5 }, (_, index) => ({ requirement_id: `REQ-${index + 1}`, qtest_id: `${25 + index}` })),
    already_uploaded: [], total_requirements: 5, remaining_requirements: 0,
  })
})

afterEach(() => vi.restoreAllMocks())

it('requires a project application and sends it with the reviewed upload', async () => {
  render(<DocumentDownload {...report} applicationScope="232:1"
    applications={[{ label: 'Selected app', value: '71' }]} />)
  expect(screen.getByText(/This is the qTest Application field assigned to every uploaded requirement/)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  fireEvent.change(screen.getByLabelText('Application'), { target: { value: 'Selected app' } })
  fireEvent.click(screen.getByRole('checkbox', { name: /reviewed all requirements/ }))
  fireEvent.click(screen.getByRole('button', { name: 'Upload to qTest' }))
  expect(await screen.findByRole('status')).toHaveTextContent('All 5 requirements are uploaded.')
  expect(requirementsApi.uploadQtest).toHaveBeenCalledWith(
    'task-1', 232, null, undefined, false, false, true, true, 'Selected app',
  )
})

it('uses the selected application as the destination for a deferred report', () => {
  render(<DocumentDownload {...report} applicationDeferred />)
  expect(screen.getByText('Select an application', { selector: 'dd' })).toBeVisible()
  fireEvent.change(screen.getByLabelText('Application'), { target: { value: 'Payments' } })
  expect(screen.getByText('Payments', { selector: 'dd' })).toBeVisible()
  expect(screen.getByText(/It also names the new qTest folder/)).toBeVisible()
})

it('clears the reviewed selection when the qTest connection changes', () => {
  const { rerender } = render(<DocumentDownload {...report} applicationScope="232:1" />)
  fireEvent.change(screen.getByLabelText('Application'), { target: { value: 'Payments' } })
  fireEvent.click(screen.getByRole('checkbox', { name: /reviewed all requirements/ }))
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeEnabled()
  rerender(<DocumentDownload {...report} applicationScope="232:2" />)
  expect(screen.getByLabelText('Application')).toHaveValue('')
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
})

it('offers reviewed API import directly in step 4 without another opt-in or manual controls', () => {
  render(<DocumentDownload {...report} />)
  expect(screen.queryByRole('group', { name: 'qTest automated import' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Import to qTest' })).toBeNull()
  expect(screen.queryByText(/Requires an IT-approved browser-automation environment/)).toBeNull()
  expect(screen.getAllByRole('button')).toHaveLength(1)
  expect(screen.queryAllByRole('radio')).toHaveLength(0)
  expect(screen.queryByRole('group', { name: 'qTest manual import' })).toBeNull()
  expect(screen.queryByText('Manual Excel import')).toBeNull()
  expect(screen.queryByText('Administrator-provided field mapping (optional)')).toBeNull()
  expect(screen.queryByText(/Create requirements using your saved qTest API token/)).toBeNull()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  expect(screen.queryByText('Open qTest sign-in browser')).toBeNull()
  expect(screen.queryByText('Check import access')).toBeNull()
  expect(screen.queryByRole('textbox', { name: 'Application reference requirement URL (optional)' })).toBeNull()
})

function importViaApi() {
  fireEvent.change(screen.getByLabelText('Application'), { target: { value: 'Payments' } })
  fireEvent.click(screen.getByRole('checkbox'))
  fireEvent.click(screen.getByRole('button', { name: 'Upload to qTest' }))
}

it('keeps publishing out of the results step and opens the dedicated fourth step explicitly', () => {
  const openStep = vi.fn()
  const { rerender } = render(<DocumentDownload {...report} qtestStep={false} onOpenQtestStep={openStep} />)
  expect(screen.getByRole('link', { name: 'Download final requirements DOCX' })).toBeVisible()
  expect(screen.queryByRole('radio', { name: 'Yes, upload to qTest' })).toBeNull()
  expect(screen.queryByRole('region', { name: 'Upload generated requirements to qTest' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Continue to qTest upload' }))
  expect(openStep).toHaveBeenCalledOnce()
  expect(requirementsApi.uploadQtest).not.toHaveBeenCalled()
  rerender(<DocumentDownload {...report} qtestStep onOpenQtestStep={openStep} />)
  expect(screen.getByRole('region', { name: 'Upload generated requirements to qTest' })).toBeVisible()
  expect(screen.getByRole('checkbox')).not.toBeChecked()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  expect(screen.queryByRole('button', { name: 'Continue to qTest upload' })).toBeNull()
})

it.each([null, 232])('shows qTest connection and review controls only in step 4 for project %s', (projectId) => {
  const { container, rerender } = render(<DocumentDownload {...report} qtestStep={false} connectedProjectId={projectId}
    connectionControls={<label>Connection token<input type="password" /></label>} />)
  expect(container.querySelector('details')).toBeNull()
  expect(container.querySelector('summary')).toBeNull()
  expect(screen.queryByText('Change qTest connection or destination')).toBeNull()
  expect(screen.queryByLabelText('Connection token')).toBeNull()
  rerender(<DocumentDownload {...report} connectedProjectId={projectId}
    connectionControls={<label>Connection token<input type="password" /></label>} />)
  const upload = screen.getByRole('region', { name: 'Upload generated requirements to qTest' })
  const panel = upload.querySelector('.workflow-panel')
  expect(upload.querySelectorAll('.workflow-panel')).toHaveLength(1)
  expect(panel).toContainElement(screen.getByLabelText('Connection token'))
  expect(panel).toContainElement(screen.getByLabelText('Application'))
  expect(panel).toContainElement(screen.getByRole('checkbox', { name: /reviewed all requirements/ }))
  expect(panel).toContainElement(screen.getByRole('button', { name: 'Upload to qTest' }))
  expect(within(screen.getByRole('group', { name: 'qTest connection settings' })).getByLabelText('Connection token')).toBeVisible()
  expect(within(screen.getByRole('region', { name: 'Report review' })).getByRole('button', { name: 'Upload to qTest' })).toBeVisible()
  expect(requirementsApi.uploadQtest).not.toHaveBeenCalled()
})

it('disables the visible connection controls while an upload is in progress', async () => {
  let finish!: (value: Awaited<ReturnType<typeof requirementsApi.uploadQtest>>) => void
  vi.mocked(requirementsApi.uploadQtest).mockReturnValue(new Promise((resolve) => { finish = resolve }))
  render(<DocumentDownload {...report} connectionControls={<label>Connection token<input type="password" /></label>} />)
  importViaApi()
  expect(screen.getByLabelText('Connection token')).toBeDisabled()
  await act(async () => finish({ success: true, message: 'Uploaded.', created: [], already_uploaded: [] }))
  expect(screen.getByLabelText('Connection token')).toBeEnabled()
})

it.each([42, null])('imports using the managed module regardless of legacy destination %s', async (moduleId) => {
  render(<DocumentDownload {...report} connectedModuleId={moduleId} />)
  fireEvent.click(screen.getByRole('button', { name: 'Upload to qTest' }))
  expect(requirementsApi.uploadQtest).not.toHaveBeenCalled()
  importViaApi()
  expect(await screen.findByRole('status')).toHaveTextContent('All 5 requirements are uploaded.')
  expect(screen.queryByRole('table')).toBeNull()
  expect(screen.queryByText(/Created now:|Previously imported:|Remaining:/)).toBeNull()
  expect(screen.getByRole('status')).not.toHaveTextContent('REQ-1')
  expect(requirementsApi.uploadQtest).toHaveBeenCalledExactlyOnceWith('task-1', 232, null, undefined, false, false, true, true, 'Payments')
  expect(window.confirm).not.toHaveBeenCalled()
  expect(screen.queryByRole('progressbar')).toBeNull()
  expect(requirementsApi.openQtestBrowser).not.toHaveBeenCalled()
  expect(requirementsApi.uploadQtestNative).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
})

it('does not depend on browser confirmation to upload reviewed requirements', async () => {
  vi.mocked(window.confirm).mockReturnValue(false)
  render(<DocumentDownload {...report} />)
  importViaApi()
  expect(await screen.findByRole('status')).toHaveTextContent('All 5 requirements are uploaded.')
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
  expect(window.confirm).not.toHaveBeenCalled()
})

it('prevents API imports without a qTest connection or requirements', () => {
  const { rerender } = render(<DocumentDownload {...report} connectedProjectId={null} />)
  expect(screen.getByRole('checkbox')).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  rerender(<DocumentDownload {...report} requirementCount={0} />)
  fireEvent.change(screen.getByLabelText('Application'), { target: { value: 'Payments' } })
  fireEvent.click(screen.getByRole('checkbox'))
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  expect(requirementsApi.uploadQtest).not.toHaveBeenCalled()
})

it('blocks reviewed uploads while a destination change is pending', () => {
  const { rerender } = render(<DocumentDownload {...report} />)
  fireEvent.change(screen.getByLabelText('Application'), { target: { value: 'Payments' } })
  fireEvent.click(screen.getByRole('checkbox'))
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeEnabled()
  rerender(<DocumentDownload {...report} destinationPending />)
  expect(screen.getByRole('checkbox')).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
  expect(screen.getByRole('note')).toHaveTextContent('Finish connecting qTest before reviewing and uploading.')
  fireEvent.click(screen.getByRole('button', { name: 'Upload to qTest' }))
  expect(requirementsApi.uploadQtest).not.toHaveBeenCalled()
})

it('reports API permission errors without retrying or opening another import workflow', async () => {
  vi.mocked(requirementsApi.uploadQtest).mockRejectedValue(new Error('qTest field lookup returned HTTP 403. No requirements were uploaded.'))
  render(<DocumentDownload {...report} />)
  importViaApi()
  expect(await screen.findByRole('alert')).toHaveTextContent('HTTP 403')
  expect(screen.queryByRole('progressbar')).toBeNull()
  expect(screen.queryByRole('status')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Prepare manual import' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeEnabled()
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
  expect(requirementsApi.prepareQtestBrowserImport).not.toHaveBeenCalled()
  expect(requirementsApi.openQtestBrowser).not.toHaveBeenCalled()
})

it('displays backend recovery guidance once without appending another retry warning', async () => {
  const message = 'qTest did not confirm the new module. Check qTest before retrying; the destination was not changed.'
  vi.mocked(requirementsApi.uploadQtest).mockRejectedValue(new Error(message))
  render(<DocumentDownload {...report} />)
  importViaApi()
  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent(message)
  expect(alert.textContent?.match(/Check qTest/g)).toHaveLength(1)
  expect(alert).not.toHaveTextContent('interrupted request')
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
})

it('warns that an interrupted request may have created records without retrying automatically', async () => {
  vi.mocked(requirementsApi.uploadQtest).mockRejectedValue(new AxiosError('Network Error', 'ERR_NETWORK'))
  render(<DocumentDownload {...report} />)
  importViaApi()
  expect(await screen.findByRole('alert')).toHaveTextContent('Check qTest before retrying an interrupted request; some records may already exist.')
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
})

it.each([true, false])('hides omitted-metadata notices and preserves relevant warnings when upload success is %s', async (success) => {
  const fallback = 'Field settings were denied (HTTP 403). Saved mapped values are verified.'
  const priority = 'Priority was unspecified for 1 requirement(s) and was not assigned.'
  const metadata = 'TIP metadata was preserved in Description instead of separate qTest fields.'
  const omitted = 'Unmapped or read-only TIP metadata was omitted from qTest and remains in the workbook: Evidence Status, Implementation Verified, Parent Requirement ID, Requirement Level, Review Required, Source Reference. qTest assigns its own system requirement IDs.'
  vi.mocked(requirementsApi.uploadQtest).mockResolvedValue({
    success, message: success ? 'All 1 requirements are uploaded.' : 'Upload stopped.',
    created: [{ requirement_id: 'HLR-001', qtest_id: '25' }], already_uploaded: [],
    total_requirements: success ? 1 : 2, remaining_requirements: success ? 0 : 1,
    warnings: [fallback, priority, metadata, omitted],
  })
  render(<DocumentDownload {...report} />)
  importViaApi()
  const result = await screen.findByRole(success ? 'status' : 'alert')
  expect(result).toHaveTextContent(success ? 'All 1 requirements are uploaded.' : 'Upload stopped.')
  expect(screen.queryByRole('table')).toBeNull()
  expect(screen.getByText(metadata)).toBeVisible()
  expect(screen.queryByText(omitted)).not.toBeInTheDocument()
  if (success) {
    expect(screen.queryByText(fallback)).not.toBeInTheDocument()
    expect(screen.queryByText(priority)).not.toBeInTheDocument()
  } else {
    expect(screen.getByText(fallback)).toBeVisible()
    expect(screen.getByText(priority)).toBeVisible()
  }
})

it('reports partial or uncertain uploads without displaying record IDs or counts', async () => {
  vi.mocked(requirementsApi.uploadQtest).mockResolvedValue({
    success: false, message: 'Connection failed; remaining outcome is uncertain.',
    created: [{ requirement_id: 'REQ-1', qtest_id: '25' }],
    already_uploaded: [{ requirement_id: 'REQ-2', qtest_id: '26' }],
    total_requirements: 5, remaining_requirements: 3,
  })
  render(<DocumentDownload {...report} />)
  importViaApi()
  const result = await screen.findByRole('alert')
  expect(result).toHaveTextContent('outcome is uncertain')
  expect(screen.queryByRole('table')).toBeNull()
  expect(screen.queryByText(/Created now:|Previously imported:|Remaining:/)).toBeNull()
  expect(result).not.toHaveTextContent('REQ-1')
  expect(result).not.toHaveTextContent('REQ-2')
  expect(result).toHaveTextContent('Check qTest before retrying')
  expect(screen.queryByRole('status')).toBeNull()
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
})

it('shows indeterminate progress and prevents duplicate clicks while an API import is pending', async () => {
  let finish!: (value: Awaited<ReturnType<typeof requirementsApi.uploadQtest>>) => void
  vi.mocked(requirementsApi.uploadQtest).mockReturnValue(new Promise((resolve) => { finish = resolve }))
  render(<DocumentDownload {...report} />)
  importViaApi()
  const button = screen.getByRole('button', { name: 'Uploading to qTest...' })
  const progress = screen.getByRole('progressbar', { name: 'Uploading requirements to qTest' })
  expect(progress).toBeVisible()
  expect(progress).not.toHaveAttribute('aria-valuenow')
  expect(progress).toHaveAttribute('aria-valuetext', 'Upload in progress')
  expect(window.confirm).not.toHaveBeenCalled()
  expect(button).toBeDisabled()
  expect(screen.getByRole('checkbox')).toBeDisabled()
  fireEvent.click(button)
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
  expect(requirementsApi.prepareQtestBrowserImport).not.toHaveBeenCalled()
  await act(async () => finish({ success: false, message: 'Stopped.', created: [], already_uploaded: [] }))
  expect(screen.getByRole('alert')).toHaveTextContent('Stopped.')
  expect(screen.queryByRole('progressbar')).toBeNull()
})

it.each([
  { taskId: 'task-2' }, { connectedProjectId: 233 }, { connectedProjectId: null }, { projectName: 'Other application' },
])('does not show a pending API result against a different report or destination: %j', async (changed) => {
  let finish!: (value: Awaited<ReturnType<typeof requirementsApi.uploadQtest>>) => void
  vi.mocked(requirementsApi.uploadQtest).mockReturnValue(new Promise((resolve) => { finish = resolve }))
  const { rerender } = render(<DocumentDownload {...report} />)
  importViaApi()
  rerender(<DocumentDownload {...report} {...changed} />)
  expect(screen.queryByRole('progressbar')).toBeNull()
  await act(async () => finish({ success: true, message: 'Old report uploaded.', created: [], already_uploaded: [] }))
  expect(screen.queryByText('Old report uploaded.')).toBeNull()
  expect(screen.getByRole('checkbox')).not.toBeChecked()
  expect(screen.getByRole('button', { name: 'Upload to qTest' })).toBeDisabled()
})

it('shows metadata-preservation notices returned by the API', async () => {
  vi.mocked(requirementsApi.uploadQtest).mockResolvedValue({
    success: true, message: 'All requirements uploaded.', created: [], already_uploaded: [],
    warnings: ['TIP metadata was preserved in Description instead of separate qTest fields: Requirement ID.'],
  })
  render(<DocumentDownload {...report} />)
  importViaApi()
  expect(await screen.findByRole('note')).toHaveTextContent('TIP metadata was preserved in Description')
})

it('keeps artifacts in results and shows the application-named root folder in step 4', () => {
  const { container, rerender } = render(<DocumentDownload {...report} qtestStep={false} />)
  expect(screen.getByText('5 requirements in the generated report')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Download all artifacts as ZIP' })).toHaveAttribute('href', '/api/v1/tasks/task-1/artifacts.zip')
  expect(screen.getByRole('link', { name: 'Download final requirements DOCX' })).toHaveAttribute('href', '/api/v1/tasks/task-1/document')
  expect(screen.getByRole('link', { name: 'Download canonical requirements JSON' })).toHaveAttribute('href', '/api/v1/tasks/task-1/analysis')
  expect(screen.getByRole('link', { name: 'Download qTest requirements XLSX' })).toHaveAttribute('href', '/api/v1/tasks/task-1/qtest-xlsx')
  expect(screen.getAllByRole('link')).toHaveLength(4)
  expect(container.querySelectorAll('input[type="file"]')).toHaveLength(0)
  expect(screen.queryByLabelText('Your qTest token')).toBeNull()
  expect(requirementsApi.download).not.toHaveBeenCalled()
  rerender(<DocumentDownload {...report} />)
  const review = screen.getByRole('region', { name: 'Report review' })
  expect(within(review).getByText('232')).toBeVisible()
  expect(within(review).getByText('Payments', { exact: true, selector: 'dd' })).toBeVisible()
  expect(review).toHaveTextContent('directly under qTest Requirements')
  expect(review).toHaveTextContent('Retrying a report reuses its original folder')
  expect(within(review).getByText('5', { exact: true })).toBeVisible()
  expect(screen.queryByText('Module 42')).toBeNull()
})

it('shows the confirmed destination returned by the backend for an older upload', async () => {
  vi.mocked(requirementsApi.uploadQtest).mockResolvedValue({
    success: true, message: 'Already uploaded.', created: [], already_uploaded: [],
    destination: { project_id: 232, module_id: 42, module_name: 'Earlier report folder' },
  })
  render(<DocumentDownload {...report} />)
  importViaApi()
  expect(await screen.findByText('Earlier report folder')).toBeVisible()
  expect(screen.queryByText('Payments', { exact: true, selector: 'dd' })).toBeNull()
})

it('leaves downloads under user control when results mount or change', () => {
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const { rerender } = render(<DocumentDownload {...report} qtestStep={false} />)
  rerender(<DocumentDownload {...report} taskId="task-2" qtestStep={false} />)
  expect(click).not.toHaveBeenCalled()
  expect(requirementsApi.download).not.toHaveBeenCalled()
  expect(screen.getAllByRole('link')).toHaveLength(4)
})

it('links confirmed uploaded requirements to their qTest records, including partial uploads', async () => {
  const projectUrl = 'https://qtest.example/p/232/portal/project#tab=requirements'
  vi.mocked(requirementsApi.uploadQtest).mockResolvedValue({
    success: false, message: 'One remaining record could not be confirmed.', project_url: projectUrl,
    created: [{ requirement_id: 'REQ-1', qtest_id: '25', qtest_url: `${projectUrl}&object=5&id=25` }],
    already_uploaded: [{ requirement_id: 'REQ-2', qtest_id: '26', qtest_url: `${projectUrl}&object=5&id=26` }],
  })
  render(<DocumentDownload {...report} />)
  expect(screen.queryByRole('link', { name: 'View uploaded requirements in qTest' })).toBeNull()
  importViaApi()
  expect(await screen.findByRole('link', { name: 'REQ-1' })).toHaveAttribute('href', `${projectUrl}&object=5&id=25`)
  expect(screen.getByRole('link', { name: 'REQ-2' })).toHaveAttribute('href', `${projectUrl}&object=5&id=26`)
  expect(screen.getByRole('link', { name: 'View uploaded requirements in qTest' })).toHaveAttribute('href', projectUrl)
  expect(within(screen.getByRole('list', { name: 'Uploaded qTest requirements' })).getAllByRole('link')).toHaveLength(2)
  expect(screen.getByRole('alert')).toHaveTextContent('Check qTest before retrying')
})