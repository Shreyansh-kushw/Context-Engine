const baseUrl = process.env.SMOKE_BASE_URL?.replace(/\/$/, '')
const fixturePath = process.env.SMOKE_FIXTURE_PATH || 'fixtures/deployment-smoke.txt'
const question = process.env.SMOKE_QUESTION || 'What is the deployment smoke-test code?'
const expectedAnswer = process.env.SMOKE_EXPECTED_ANSWER || 'CE-SMOKE-2026'
const timeoutMs = Number(process.env.SMOKE_TIMEOUT_MS || 180000)
const pollIntervalMs = Number(process.env.SMOKE_POLL_INTERVAL_MS || 3000)

if (!baseUrl || !fixturePath) {
  throw new Error('Set SMOKE_BASE_URL and SMOKE_FIXTURE_PATH to run the real-backend deployment smoke test.')
}
if (process.env.NEXT_PUBLIC_DEMO_MODE === 'true') {
  throw new Error('Deployment smoke test must not run with NEXT_PUBLIC_DEMO_MODE=true.')
}

const fixture = new Blob([await (await import('node:fs/promises')).readFile(fixturePath)], {
  type: fixturePath.toLowerCase().endsWith('.txt') ? 'text/plain' : 'application/pdf',
})
const upload = new FormData()
upload.append('files', fixture, fixturePath.split('/').pop())

let ownerCookie = ''
async function request(path, init = {}) {
  const headers = new Headers(init.headers)
  if (ownerCookie) headers.set('Cookie', ownerCookie)
  const response = await fetch(`${baseUrl}${path}`, { ...init, headers })
  const setCookies = response.headers.getSetCookie?.() || []
  if (setCookies.length > 0) ownerCookie = setCookies.map((cookie) => cookie.split(';', 1)[0]).join('; ')
  const body = await response.text()
  let parsed = body
  try {
    parsed = JSON.parse(body)
  } catch {}
  if (!response.ok) {
    throw new Error(`${init?.method || 'GET'} ${path} failed (${response.status}): ${body}`)
  }
  return parsed
}

const uploaded = await request('/api/upload-files', { method: 'POST', body: upload })
const jobId = uploaded.job_id || uploaded.jobId
if (!jobId) throw new Error('Upload response did not contain a job_id.')

const deadline = Date.now() + timeoutMs
let status
while (Date.now() < deadline) {
  status = await request(`/api/status/${encodeURIComponent(jobId)}`)
  const normalized = String(status?.status || status?.state || status).toLowerCase()
  if (['completed', 'success', 'done', 'ready'].includes(normalized)) break
  if (['failed', 'error'].includes(normalized) || status?.error) {
    throw new Error(`Backend processing failed: ${JSON.stringify(status)}`)
  }
  await new Promise((resolve) => setTimeout(resolve, pollIntervalMs))
}

const completed = String(status?.status || status?.state || status).toLowerCase()
if (!['completed', 'success', 'done', 'ready'].includes(completed)) {
  throw new Error(`Timed out waiting for backend processing. Last status: ${JSON.stringify(status)}`)
}

const answer = await request('/api/qna', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ query: question, job_id: jobId }),
})
const answerText = typeof answer === 'string' ? answer : answer.answer || answer.response || ''
const sources = Array.isArray(answer?.sources) ? answer.sources : []
if (!answerText.includes(expectedAnswer)) {
  throw new Error(`Q&A response did not contain expected fixture value "${expectedAnswer}": ${answerText}`)
}
if (sources.length === 0) {
  throw new Error('Q&A response contained no backend sources; refusing to count this as a RAG smoke-test pass.')
}

console.log(`Backend deployment smoke test passed for job ${jobId}; answer included the expected fixture value and ${sources.length} source(s).`)
