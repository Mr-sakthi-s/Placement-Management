import { getToken } from './api.js'

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

function shortlistPath(role) {
  return `/api/v1/${role === 'coordinator' ? 'coordinator' : 'admin'}/shortlists`
}

async function request(path, { method = 'GET', body } = {}) {
  const headers = { Accept: 'application/json' }
  if (body && !(body instanceof FormData)) headers['Content-Type'] = 'application/json'
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    })
  } catch {
    throw new Error('Could not reach the placement API. Confirm FastAPI is running at the configured API URL.')
  }
  const result = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = Array.isArray(result.detail)
      ? result.detail.map(item => item.msg).join(', ')
      : result.detail
    throw new Error(detail || `Request failed (${response.status})`)
  }
  return result
}

export function parseJobDescription(role, { file, text }) {
  const body = new FormData()
  if (file) body.append('file', file)
  else if (text) body.append('jd_text', text)
  return request(`${shortlistPath(role)}/parse-jd`, { method: 'POST', body })
}

export function runShortlisting(role, payload, candidateFile) {
  if (candidateFile) {
    const body = new FormData()
    body.append('payload', JSON.stringify(payload))
    body.append('candidate_file', candidateFile)
    return request(`${shortlistPath(role)}/run`, { method: 'POST', body })
  }
  return request(`${shortlistPath(role)}/run`, { method: 'POST', body: payload })
}

export function listShortlists(role) {
  return request(shortlistPath(role))
}

export function updateShortlistDecision(role, runId, studentId, decision) {
  return request(`${shortlistPath(role)}/${runId}/results/${studentId}`, {
    method: 'PATCH',
    body: { decision },
  })
}

export async function downloadShortlist(role, runId) {
  const headers = { Authorization: `Bearer ${getToken()}` }
  let response
  try {
    response = await fetch(`${API_BASE}${shortlistPath(role)}/${runId}/export.xlsx`, { headers })
  } catch {
    throw new Error('Could not reach the placement API. Confirm FastAPI is running at the configured API URL.')
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    throw new Error(payload.detail || `Excel download failed (${response.status})`)
  }
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = `shortlist_${runId}.xlsx`
  link.click()
  URL.revokeObjectURL(url)
}
