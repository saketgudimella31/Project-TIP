import axios from 'axios'

// Keep the existing API client and endpoints unchanged.
const requirementsClient = axios.create({ baseURL: '/api/v1', timeout: 30_000 })

export interface AnalysisOptions {
  target_application: string
  defer_application?: boolean
  memory_project_id?: string
  analysis_mode: 'FULL' | 'INCREMENTAL' | 'UNKNOWN'
  code_source: 'uploads' | 'repository' | 'local' | 'indexed'
  upload_kind: 'LOCAL_FILES' | 'LOCAL_FOLDER' | 'ARCHIVE'
  repo_url?: string
  local_path?: string
  branch?: string
  selected_path?: string
  indexed_repo_id?: string
  focus?: string
  model?: string
  temperature?: number
  max_output_tokens?: number
  request_timeout_seconds?: number
  top_p?: number
  reasoning_effort?: 'none' | 'minimal' | 'low' | 'medium' | 'high' | 'xhigh'
  verbosity?: 'low' | 'medium' | 'high'
  allow_unverified_parameters?: boolean
  jira_issue_keys: string[]
}

export interface ModelProfile {
  id: string
  request_model?: string | null
  input_token_budget: number
  output_token_reserve: number
  context_token_limit: number
  supports_temperature: boolean
  temperature_min: number
  temperature_max: number
  temperature_default?: number | null
  supports_top_p?: boolean
  top_p_min?: number
  top_p_max?: number
  reasoning_effort_options?: NonNullable<AnalysisOptions['reasoning_effort']>[]
  verbosity_options?: NonNullable<AnalysisOptions['verbosity']>[]
  defaults?: {
    max_output_tokens: number
    request_timeout_seconds: number
  } & Pick<AnalysisOptions, 'temperature' | 'top_p' | 'reasoning_effort' | 'verbosity'>
}

export interface ConnectionStatus {
  gateway_connected: boolean
  gateway_configured: boolean
  qtest_connected: boolean
  qtest_configured: boolean
  qtest_project_id: number | null
  qtest_module_id?: number | null
  qtest_connection_revision?: number
  jira_connected: boolean
  jira_configured: boolean
  jira_base_url?: string
  jira_auth_method: 'auto' | 'basic' | 'bearer'
  require_connection_sessions: boolean
}

export interface QTestApplications {
  project_id: number
  field_id: number | null
  applications: { label: string; value: string | null }[]
}

export interface EvidenceImport {
  files: { name: string; content: string }[]
}

export interface QTestDestinationResult {
  project_id: number
  module_id: number | null
  module_name: string
  connection: ConnectionStatus
}

export interface QTestModuleResult extends QTestDestinationResult {
  source_id: number
  source_type: 'requirement' | 'module'
}

export interface QTestModules {
  project_id: number
  modules: { id: number; name: string; parent_id: number | null; path: string }[]
}

export interface QTestAccessResult {
  project_id: number
  project_accessible: boolean
  fields_readable: boolean
  checks: { name: string; path: string; http_status: number | null; response_format: string | null }[]
  message: string
}

export interface QTestUploadResult {
  success: boolean
  message: string
  destination?: { project_id: number; module_id: number | null; module_name: string }
  total_requirements?: number
  remaining_requirements?: number
  warnings?: string[]
  project_url?: string
  created: { requirement_id: string; qtest_id: string; qtest_url?: string }[]
  already_uploaded: { requirement_id: string; qtest_id: string; qtest_url?: string }[]
}

export interface Evidence {
  sourceType: 'CODE' | 'DESIGN_DOCUMENT' | 'JIRA_USER_STORY' | 'RAW_REQUIREMENT'
  sourceName: string
  filePath: string | null
  externalId: string | null
  worksheet: string | null
  symbol?: string | null
  section?: string | null
  row: number | null
  lineStart: number | null
  lineEnd: number | null
  evidenceDescription: string
}

export interface Requirement {
  id: string
  requirement: string
  acceptanceCriterion: string
  priority: string | number | null
  requirementOrigin: string[]
  sourceEvidence: Evidence[]
  implementationEvidenceStatus: string
  evidenceStatus: string
  validationNotes: string
  childRequirements?: {
    name: string
    requirement: string
    acceptanceCriterion: string
  }[]
}

export interface Analysis {
  status: 'SUCCESS'
  schemaVersion: '2.0'
  documentTitle: string
  executiveSummary: string
  highLevelRequirements: Requirement[]
  nonFunctionalRequirements: Requirement[]
  evidenceConflicts: unknown[]
  limitations: string[]
  warnings: string[]
  validationStatement: string
}

export interface AnalysisTask {
  task_id: string
  task_name?: string
  output_summary?: string
  document_available?: boolean
  status: 'pending' | 'running' | 'success' | 'failed' | 'cancelled'
  progress: number
  message: string
  created_at: string
  error?: string
  metadata?: { kind?: string; target_application?: string; application_deferred?: boolean; repo_url?: string; filename?: string }
  result?: {
    analysis?: Analysis
    canonical?: {
      project: {
        projectName: string
        analysisMode: 'CODEBASE' | 'DOCUMENTS' | 'COMBINED'
        implementationVerified: 'YES' | 'NO' | 'PARTIAL'
      }
      analysisSummary: {
        parentRequirements: number
        childRequirements: number
        totalRequirements: number
      }
    }
    files_processed?: number
    files_indexed?: number
    files_analyzed?: number
    repository_coverage?: {
      indexedCodeFiles: number
      retrievedCodeFiles: number
      retrievedCharacters: number
      selectionMethod: string
      analysisBatchCount: number
    } | null
    repo_id?: string
    duration_ms?: number
  }
}

export interface Configuration {
  gateway_configured: boolean
  gateway_auth_configured: boolean
  analysis_prompts_configured?: boolean
  analysis_prompt_issue?: string | null
  rag_configured: boolean
  persistence_configured: boolean
  persistence_backend: string
  graph_backend: 'kuzu' | 'sqlite'
  graph_configured: boolean
  retrieval_backend: string
  graph_limitations: string[]
  embedding_provider?: 'hash' | 'sentence_transformers'
  semantic_search?: boolean
  diagram_renderer_configured?: boolean
  diagram_renderer_issue?: string | null
  jira_configured: boolean
  server_directories_enabled: boolean
  max_upload_bytes: number
  max_extracted_bytes?: number
  max_supporting_file_bytes?: number
  max_files: number
  max_archive_files?: number
  max_archive_entries?: number
  max_artifact_characters: number
  max_repository_files: number
  max_repository_bytes: number
  max_repository_file_bytes: number
  repository_clone_timeout_seconds: number
  max_analysis_files: number
  max_analysis_characters: number
  analysis_batch_files: number
  analysis_batch_characters: number
  analysis_batch_concurrency: number
  max_graph_index_files?: number
  max_graph_index_characters?: number
  max_knowledge_index_files?: number
  max_knowledge_index_characters?: number
}

export interface Uploads {
  code_files: File[]
  design_files: File[]
  requirements_files: File[]
  story_files: File[]
}

export function errorMessage(error: unknown): string {
  if (axios.isAxiosError<{ detail?: unknown }>(error)) {
    const detail = error.response?.data?.detail
    return typeof detail === 'string'
      ? detail
      : detail ? JSON.stringify(detail) : error.message
  }
  return error instanceof Error ? error.message : 'Unexpected request failure'
}

export const requirementsApi = {
  connections: async () => (await requirementsClient.get<ConnectionStatus>('/connections')).data,
  connectGateway: async (consumer_key: string, hmac_secret: string, model?: string) => (
    await requirementsClient.post<ConnectionStatus>('/connections/gateway',
      { consumer_key, hmac_secret, ...(model ? { model } : {}) }, { timeout: 0 })
  ).data,
  connectQtest: async (project_id: number, token: string, module_id?: number | null) => (
    await requirementsClient.post<ConnectionStatus>('/connections/qtest',
      { project_id, token, ...(module_id !== undefined ? { module_id } : {}) }, { timeout: 60_000 })
  ).data,
  resolveQtestModule: async (project_id: number, reference: string) => (
    await requirementsClient.post<QTestModuleResult>('/connections/qtest/resolve-module',
      { project_id, reference }, { timeout: 90_000 })
  ).data,
  qtestModules: async (project_id: number, signal?: AbortSignal) => (
    await requirementsClient.get<QTestModules>('/connections/qtest/modules',
      { params: { project_id }, signal, timeout: 60_000 })
  ).data,
  selectQtestDestination: async (project_id: number, module_id: number | null) => (
    await requirementsClient.post<QTestDestinationResult>('/connections/qtest/destination',
      { project_id, module_id }, { timeout: 60_000 })
  ).data,
  createQtestModule: async (project_id: number, name: string, parent_id: number | null) => (
    await requirementsClient.post<QTestDestinationResult>('/connections/qtest/modules',
      { project_id, name, parent_id, confirmed: true }, { timeout: 90_000 })
  ).data,
  checkQtestAccess: async (project_id: number) => (
    await requirementsClient.get<QTestAccessResult>('/connections/qtest/access',
      { params: { project_id }, timeout: 90_000 })
  ).data,
  connectJira: async (email: string, token: string, auth_method: 'basic' | 'bearer' = 'bearer') => (
    await requirementsClient.post<ConnectionStatus>('/connections/jira', { email, token, auth_method })
  ).data,
  fetchJiraEvidence: async (issue_keys: string[]) => (
    await requirementsClient.post<EvidenceImport>('/connections/jira/evidence', { issue_keys }, { timeout: 0 })
  ).data,
  qtestApplications: async (project_id: number, signal?: AbortSignal) => (
    await requirementsClient.get<QTestApplications>('/connections/qtest/applications',
      { params: { project_id }, timeout: 0, signal })
  ).data,
  disconnect: async (service: 'gateway' | 'qtest' | 'jira') => (
    await requirementsClient.delete<ConnectionStatus>(`/connections/${service}`)
  ).data,
  modelProfiles: async () => (await requirementsClient.get<{ models: ModelProfile[] }>('/models')).data.models,
  uploadQtest: async (taskId: string, project_id: number, _module_id?: number | null, field_mapping?: Record<string, unknown>, preserve_unmapped = false, allow_project_defaults = false, allow_observed_fields = false, omit_unmapped = false, application?: string) => (
    await requirementsClient.post<QTestUploadResult>(`/tasks/${taskId}/qtest-upload`,
      { project_id, module_id: null, confirmed: true, ...(field_mapping ? { field_mapping } : {}),
        ...(preserve_unmapped ? { preserve_unmapped: true } : {}),
        ...(allow_project_defaults ? { allow_project_defaults: true } : {}),
        ...(allow_observed_fields ? { allow_observed_fields: true } : {}),
        ...(omit_unmapped ? { omit_unmapped: true } : {}),
        ...(application ? { application } : {}) }, { timeout: 0 })
  ).data,
  openQtestBrowser: async (project_id: number) => (
    await requirementsClient.post<{ message: string }>('/connections/qtest/browser', { project_id }, { timeout: 90_000 })
  ).data,
  uploadQtestNative: async (taskId: string, project_id: number) => (
    await requirementsClient.post<QTestUploadResult>(`/tasks/${taskId}/qtest-native-upload`,
      { project_id, confirmed: true, preserve_unmapped: true }, { timeout: 0 })
  ).data,
  configuration: () => requirementsClient.get<Configuration>('/configuration'),
  submit: (options: AnalysisOptions, uploads: Uploads) => {
    const form = new FormData()
    form.append('options', JSON.stringify(options))
    for (const [field, files] of Object.entries(uploads)) {
      for (const file of files) {
        form.append(field, file, file.webkitRelativePath || file.name)
      }
    }
    return requirementsClient.post<{ task_id: string }>('/analysis', form, { timeout: 0 })
  },
  task: (taskId: string) => requirementsClient.get<AnalysisTask>(`/tasks/${taskId}`),
  tasks: () => requirementsClient.get<{ tasks: AnalysisTask[] }>('/tasks', {
    params: { limit: 1000, include_result: false },
  }),
  clearAnalysisHistory: () => requirementsClient.delete<{
    deleted_count: number
    active_count: number
    deleted_task_ids: string[]
  }>('/tasks/analysis-history'),
  cancel: (taskId: string) => requirementsClient.post(`/tasks/${taskId}/cancel`),
  documentUrl: (taskId: string) => `/api/v1/tasks/${taskId}/document`,
  qtestUrl: (taskId: string) => `/api/v1/tasks/${taskId}/qtest-xlsx`,
  prepareQtestBrowserImport: async (taskId: string, project_id: number) => (
    await requirementsClient.get<{ project_id: number; module_id: number | null; qtest_url: string; download_url: string }>(
      `/tasks/${taskId}/qtest-browser-import`, { params: { project_id } },
    )
  ).data,
  downloadQtest: async (taskId: string) => (
    await requirementsClient.get<Blob>(`/tasks/${taskId}/qtest-xlsx`, { responseType: 'blob' })
  ).data,
  artifactsUrl: (taskId: string) => `/api/v1/tasks/${taskId}/artifacts.zip`,
  download: async (taskId: string) => (
    await requirementsClient.get<Blob>(`/tasks/${taskId}/document`, { responseType: 'blob' })
  ).data,
  analysisUrl: (taskId: string) => `/api/v1/tasks/${taskId}/analysis`,
}
