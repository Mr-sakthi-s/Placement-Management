import { getToken } from './api.js'

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

async function request(path, { method = 'GET', body } = {}) {
  const headers = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let response
  try { response = await fetch(`${API_BASE}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }) }
  catch { throw new Error('Could not reach the placement API. Confirm FastAPI is running at the configured API URL.') }
  const result = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(result.detail || `Request failed (${response.status})`)
  return result
}

export async function listEligible({ department = '', batch = '', status = '', search = '' } = {}) {
  const params = new URLSearchParams()
  if (department) params.set('department_id', department)
  if (batch) params.set('batch_id', batch)
  if (status) params.set('status', status)
  if (search.trim()) params.set('search', search.trim())
  const query = params.toString()
  return request(`/api/v1/admin/invitations/eligible${query ? `?${query}` : ''}`)
}

export const listDepartments = () => request('/api/v1/admin/departments')
export const listBatches = () => request('/api/v1/admin/academic-batches')
export const issue = onboarding_row_ids => request('/api/v1/admin/invitations', {
  method: 'POST', body: { onboarding_row_ids },
})
export const retry = (invitationId, regenerate_password = false) => request(
  `/api/v1/admin/invitations/${invitationId}/retry`,
  { method: 'POST', body: { regenerate_password } },
)
export const history = invitationId => request(`/api/v1/admin/invitations/${invitationId}/history`)
