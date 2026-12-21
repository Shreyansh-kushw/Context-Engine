// Browser API client. All requests stay on the Next.js origin and are
// forwarded to FastAPI by trusted server-side route handlers.
const API_BASE = '/api'


export interface UploadResponse {
  job_id: string
  message: string
  status?: string
}

export interface SourceItem {
  filename: string
  chunk_id?: number
  page?: number | null
}

export interface QnAResponse {
  answer: string
  sources?: SourceItem[]
}

export type JobStatusType =
  | 'pending'
  | 'processing'
  | 'in_progress'
  | 'completed'
  | 'done'
  | 'ready'
  | 'success'
  | 'failed'
  | 'error'

export interface JobStatusResponse {
  status: JobStatusType | string
  message?: string
  progress?: number // 0 to 100
  step?: string
  total_chunks?: number
  detail?: string
  error?: string
}

/**
 * Common headers for same-origin Next.js route handlers.
 * Backend credentials are never sent by browser code.
 */
export function getAuthHeaders(
  customHeaders: Record<string, string> = {},
): Record<string, string> {
  return customHeaders
}

function getApiErrorMessage(data: unknown, fallback: string): string {
  if (typeof data === 'string') return data
  if (!data || typeof data !== 'object') return fallback

  const payload = data as { detail?: unknown; message?: unknown }
  if (typeof payload.detail === 'string') return payload.detail
  if (payload.detail && typeof payload.detail === 'object') {
    const detail = payload.detail as { message?: unknown }
    if (typeof detail.message === 'string') return detail.message
  }
  return typeof payload.message === 'string' ? payload.message : fallback
}

export async function uploadFiles(files: File[]): Promise<UploadResponse> {
  const formData = new FormData()
  files.forEach((file) => formData.append('files', file))

  const headers = getAuthHeaders()

  const res = await fetch(`${API_BASE}/upload-files`, {
    method: 'POST',
    headers,
    body: formData,
  })

  if (!res.ok) {
    let errorMsg = `Upload failed (${res.status})`
    try {
      errorMsg = getApiErrorMessage(await res.json(), errorMsg)
    } catch {
      // Ignore JSON parse error
    }
    throw new Error(errorMsg)
  }
  return res.json()
}

/**
 * Polls the backend status endpoint for a given jobId.
 * Handles different backend status routes (/status/{jobId}, /status?job_id=..., /job-status/{jobId})
 * and handles both raw string returns ("Processing", "Success", "Failed") and JSON object responses.
 */
export async function checkJobStatus(jobId: string): Promise<JobStatusResponse> {
  const encodedId = encodeURIComponent(jobId)
  const headers = getAuthHeaders({ Accept: 'application/json' })

  // Try primary endpoint pattern: GET /status/{job_id}
  let res = await fetch(`${API_BASE}/status/${encodedId}`, {
    method: 'GET',
    headers,
  })

  // Fallback pattern 1: GET /job-status/{job_id} if 404
  if (res.status === 404) {
    res = await fetch(`${API_BASE}/job-status/${encodedId}`, {
      method: 'GET',
      headers,
    })
  }

  // Fallback pattern 2: GET /status?job_id={job_id} if still 404
  if (res.status === 404) {
    res = await fetch(`${API_BASE}/status?job_id=${encodedId}`, {
      method: 'GET',
      headers,
    })
  }

  if (!res.ok) {
    let errorMsg = `Status check failed (${res.status})`
    if (res.status === 403) {
      errorMsg = 'Unauthorized: Access to this job was denied.'
    }
    try {
      errorMsg = getApiErrorMessage(await res.json(), errorMsg)
    } catch {
      // Ignore JSON parse error
    }
    throw new Error(errorMsg)
  }

  const data = await res.json()

  // 1. Backend returns a raw string (e.g. "Processing", "Success", "Failed")
  if (typeof data === 'string') {
    const lower = data.toLowerCase().trim()
    if (
      lower === 'success' ||
      lower === 'completed' ||
      lower === 'done' ||
      lower === 'ready'
    ) {
      return { status: 'completed', message: 'Indexing complete' }
    }
    if (lower === 'failed' || lower === 'error') {
      return { status: 'failed', error: 'Backend reported processing failure' }
    }
    return { status: 'processing', message: 'Processing document...' }
  }

  // 2. Backend returns null or empty
  if (!data) {
    return { status: 'processing', message: 'Waiting for task to register...' }
  }

  // 3. Backend returns an object (e.g. { "status": "Success" } or { "status": "Processing" })
  let rawStatus = (data.status || data.state || '').toString().toLowerCase().trim()

  if (!rawStatus) {
    if (
      data.completed === true ||
      data.is_completed === true ||
      data.ready === true ||
      data.success === true
    ) {
      rawStatus = 'completed'
    } else if (data.failed === true || data.error) {
      rawStatus = 'failed'
    } else {
      rawStatus = 'processing'
    }
  } else if (
    rawStatus === 'success' ||
    rawStatus === 'done' ||
    rawStatus === 'ready'
  ) {
    rawStatus = 'completed'
  } else if (rawStatus === 'error') {
    rawStatus = 'failed'
  }

  return {
    status: rawStatus,
    message:
      data.message ||
      data.detail ||
      (rawStatus === 'completed'
        ? 'Indexing complete'
        : 'Processing document...'),
    progress: typeof data.progress === 'number' ? data.progress : undefined,
    step: data.step,
    total_chunks: data.total_chunks ?? data.chunks_count,
    detail: typeof data.detail === 'string' ? data.detail : undefined,
    error:
      typeof data.error === 'string'
        ? data.error
        : rawStatus === 'failed'
          ? data.detail || 'Processing failed'
          : undefined,
  }
}

export async function askQuestion(
  query: string,
  jobId: string,
): Promise<QnAResponse> {
  const headers = getAuthHeaders({ 'Content-Type': 'application/json' })

  const res = await fetch(`${API_BASE}/qna`, {
    method: 'POST',
    headers,
    body: JSON.stringify({ query, job_id: jobId }),
  })

  if (!res.ok) {
    let errorMsg = `Request failed (${res.status})`
    if (res.status === 403) {
      errorMsg = 'Unauthorized: You do not own this document session.'
    }
    try {
      errorMsg = getApiErrorMessage(await res.json(), errorMsg)
    } catch {
      // Ignore JSON parse error
    }
    throw new Error(errorMsg)
  }

  const data = await res.json()
  // Backend may return a raw string or an object with an "answer" field and "sources"
  if (typeof data === 'string') {
    return { answer: data, sources: [] }
  }

  const answer = data.answer ?? data.response ?? data.message ?? ''
  const rawSources = Array.isArray(data.sources) ? data.sources : []
  const sources: SourceItem[] = rawSources.map((s: any) => ({
    filename: typeof s === 'string' ? s : s?.filename || 'Document',
    chunk_id: typeof s?.chunk_id === 'number' ? s.chunk_id : undefined,
    page: s?.page ?? null,
  }))

  return { answer, sources }
}
