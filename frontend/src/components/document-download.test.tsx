import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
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
  taskId: 'task-1', automatically: false, connectedProjectId: 232,
  connectedModuleId: 42, requirementCount: 5,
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

it('offers only API import without mapping, manual, or browser automation controls', () => {
  render(<DocumentDownload {...report} />)
  expect(screen.queryByRole('group', { name: 'qTest automated import' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Import to qTest' })).toBeNull()
  expect(screen.queryByText(/Requires an IT-approved browser-automation environment/)).toBeNull()
  expect(screen.getAllByRole('button')).toHaveLength(1)
  expect(screen.queryByRole('radio')).toBeNull()
  expect(screen.queryByRole('group', { name: 'qTest manual import' })).toBeNull()
  expect(screen.queryByText('Manual Excel import')).toBeNull()
  expect(screen.queryByText('Administrator-provided field mapping (optional)')).toBeNull()
  expect(screen.queryByText(/Create requirements using your saved qTest API token/)).toBeNull()
  expect(screen.getByRole('button', { name: 'Import via qTest API' })).toBeDisabled()
  expect(screen.queryByText('Open qTest sign-in browser')).toBeNull()
  expect(screen.queryByText('Check import access')).toBeNull()
})

function importViaApi() {
  fireEvent.click(screen.getByRole('checkbox'))
  fireEvent.click(screen.getByRole('button', { name: 'Import via qTest API' }))
}

it.each([42, null])('imports using the saved API session and destination %s after confirmation', async (moduleId) => {
  render(<DocumentDownload {...report} connectedModuleId={moduleId} />)
  fireEvent.click(screen.getByRole('button', { name: 'Import via qTest API' }))
  expect(requirementsApi.uploadQtest).not.toHaveBeenCalled()
  importViaApi()
  expect(await screen.findByRole('status')).toHaveTextContent('All 5 requirements are uploaded.')
  expect(screen.getByRole('status')).toHaveTextContent('Created now: 5')
  expect(screen.getByRole('status')).toHaveTextContent('Remaining: 0')
  expect(screen.getByRole('status')).toHaveTextContent('REQ-1 → 25')
  expect(requirementsApi.uploadQtest).toHaveBeenCalledExactlyOnceWith('task-1', 232, moduleId, undefined, true, false, true)
  expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('approve mapping Status, Priority, Type, Application, and Testable'))
  expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('stop before creating records'))
  expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('Blank Priority values are left unassigned'))
  expect(window.confirm).not.toHaveBeenCalledWith(expect.stringContaining('Name and Description only'))
  expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('Observed values do not prove field writability or a complete schema'))
  expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('Create 5 requirements in qTest project 232'))
  expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining(moduleId === null ? 'Requirements root' : 'module 42'))
  expect(window.confirm).toHaveBeenCalledWith(expect.stringContaining('will be preserved in Description'))
  expect(requirementsApi.openQtestBrowser).not.toHaveBeenCalled()
  expect(requirementsApi.uploadQtestNative).not.toHaveBeenCalled()
  expect(screen.getByRole('button', { name: 'Import via qTest API' })).toBeDisabled()
})

it('does not call the API when creation confirmation is cancelled', () => {
  vi.mocked(window.confirm).mockReturnValue(false)
  render(<DocumentDownload {...report} />)
  importViaApi()
  expect(requirementsApi.uploadQtest).not.toHaveBeenCalled()
  expect(screen.queryByRole('status')).toBeNull()
})

it('prevents API imports without a qTest connection or requirements', () => {
  const { rerender } = render(<DocumentDownload {...report} connectedProjectId={null} />)
  expect(screen.getByRole('checkbox')).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Import via qTest API' })).toBeDisabled()
  rerender(<DocumentDownload {...report} requirementCount={0} />)
  fireEvent.click(screen.getByRole('checkbox'))
  expect(screen.getByRole('button', { name: 'Import via qTest API' })).toBeDisabled()
  expect(requirementsApi.uploadQtest).not.toHaveBeenCalled()
})

it('reports API permission errors without retrying or opening another import workflow', async () => {
  vi.mocked(requirementsApi.uploadQtest).mockRejectedValue(new Error('qTest field lookup returned HTTP 403. No requirements were uploaded.'))
  render(<DocumentDownload {...report} />)
  importViaApi()
  expect(await screen.findByRole('alert')).toHaveTextContent('HTTP 403')
  expect(screen.queryByRole('status')).toBeNull()
  expect(screen.queryByRole('button', { name: 'Prepare manual import' })).toBeNull()
  expect(screen.getByRole('button', { name: 'Import via qTest API' })).toBeEnabled()
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
  expect(requirementsApi.prepareQtestBrowserImport).not.toHaveBeenCalled()
  expect(requirementsApi.openQtestBrowser).not.toHaveBeenCalled()
})

it('reports partial or uncertain API outcomes with their created IDs', async () => {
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
  expect(result).toHaveTextContent('Created now: 1')
  expect(result).toHaveTextContent('Previously imported: 1')
  expect(result).toHaveTextContent('Remaining: 3')
  expect(result).toHaveTextContent('REQ-1 → 25')
  expect(result).toHaveTextContent('Check qTest before retrying')
  expect(screen.queryByRole('status')).toBeNull()
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
})

it('prevents duplicate clicks and review changes while an API import is pending', async () => {
  let finish!: (value: Awaited<ReturnType<typeof requirementsApi.uploadQtest>>) => void
  vi.mocked(requirementsApi.uploadQtest).mockReturnValue(new Promise((resolve) => { finish = resolve }))
  render(<DocumentDownload {...report} />)
  importViaApi()
  const button = screen.getByRole('button', { name: 'Importing via API...' })
  expect(button).toBeDisabled()
  expect(screen.getByRole('checkbox')).toBeDisabled()
  fireEvent.click(button)
  expect(requirementsApi.uploadQtest).toHaveBeenCalledOnce()
  expect(requirementsApi.prepareQtestBrowserImport).not.toHaveBeenCalled()
  await act(async () => finish({ success: false, message: 'Stopped.', created: [], already_uploaded: [] }))
  expect(screen.getByRole('alert')).toHaveTextContent('Stopped.')
})

it.each([
  { taskId: 'task-2' }, { connectedProjectId: 233 }, { connectedModuleId: 43 }, { connectedProjectId: null },
])('does not show a pending API result against a different report or destination: %j', async (changed) => {
  let finish!: (value: Awaited<ReturnType<typeof requirementsApi.uploadQtest>>) => void
  vi.mocked(requirementsApi.uploadQtest).mockReturnValue(new Promise((resolve) => { finish = resolve }))
  const { rerender } = render(<DocumentDownload {...report} />)
  importViaApi()
  rerender(<DocumentDownload {...report} {...changed} />)
  await act(async () => finish({ success: true, message: 'Old report uploaded.', created: [], already_uploaded: [] }))
  expect(screen.queryByText('Old report uploaded.')).toBeNull()
  expect(screen.getByRole('checkbox')).not.toBeChecked()
  expect(screen.getByRole('button', { name: 'Import via qTest API' })).toBeDisabled()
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

it('keeps all generated artifact links and the saved destination', () => {
  const { container } = render(<DocumentDownload {...report} />)
  expect(screen.getByText('5 requirements in the generated report')).toBeVisible()
  expect(screen.getByText(/Project 232 \/ Requirements \/ Module 42/)).toBeVisible()
  expect(screen.getByRole('link', { name: 'Download all artifacts (ZIP)' })).toHaveAttribute('href', '/api/v1/tasks/task-1/artifacts.zip')
  expect(screen.getByRole('link', { name: 'Final requirements DOCX' })).toHaveAttribute('href', '/api/v1/tasks/task-1/document')
  expect(screen.getByRole('link', { name: 'Canonical requirements JSON' })).toHaveAttribute('href', '/api/v1/tasks/task-1/analysis')
  expect(screen.getByRole('link', { name: 'qTest requirements XLSX' })).toHaveAttribute('href', '/api/v1/tasks/task-1/qtest-xlsx')
  expect(screen.getAllByRole('link')).toHaveLength(4)
  expect(container.querySelectorAll('input[type="file"]')).toHaveLength(0)
  expect(screen.queryByLabelText('Your qTest token')).toBeNull()
  expect(requirementsApi.download).not.toHaveBeenCalled()
})

it('automatically downloads the consolidated requirements DOCX only once', async () => {
  vi.mocked(requirementsApi.download).mockResolvedValue(new Blob(['word']))
  const create = vi.fn(() => 'blob:test-document')
  Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: create })
  Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: vi.fn() })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const { rerender } = render(<DocumentDownload {...report} automatically />)
  await waitFor(() => expect(click).toHaveBeenCalledOnce())
  expect(requirementsApi.download).toHaveBeenCalledWith('task-1')
  expect(create).toHaveBeenCalledOnce()
  rerender(<DocumentDownload {...report} automatically />)
  expect(requirementsApi.download).toHaveBeenCalledOnce()
})

it('shows automatic download failures and keeps all output links available', async () => {
  vi.mocked(requirementsApi.download).mockRejectedValue(new Error('Network failed'))
  render(<DocumentDownload {...report} automatically />)
  expect(await screen.findByRole('alert')).toHaveTextContent('Automatic DOCX download failed: Network failed')
  expect(screen.getAllByRole('link')).toHaveLength(4)
})