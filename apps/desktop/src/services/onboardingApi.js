import { getToken } from './api.js'

const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'

async function request(path, { method = 'GET', body } = {}) {
  const headers = { Accept: 'application/json' }
  if (typeof body === 'string') headers['Content-Type'] = 'application/json'
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let response
  try { response = await fetch(`${API_BASE}${path}`, { method, headers, body }) }
  catch { throw new Error('Could not reach the placement API. Confirm FastAPI is running at the configured API URL.') }
  const result = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(result.detail || `Request failed (${response.status})`)
  return result
}

export const listBatches = () => request('/api/v1/coordinator/onboarding/academic-batches')
export const listDepartments = () => request('/api/v1/coordinator/onboarding/department-scope')
export const listMine = () => request('/api/v1/coordinator/onboarding/submissions')
export const getMine = id => request(`/api/v1/coordinator/onboarding/submissions/${id}`)
export const submitMine = id => request(`/api/v1/coordinator/onboarding/submissions/${id}/submit`, { method: 'POST' })
export const uploadMine = (file, batchId, supersedesId) => {
  const body = new FormData()
  body.append('file', file)
  body.append('academic_batch_id', batchId)
  if (supersedesId) body.append('supersedes_submission_id', supersedesId)
  return request('/api/v1/coordinator/onboarding/submissions', { method: 'POST', body })
}
export async function downloadTemplate() {
  const headers = { Authorization: `Bearer ${getToken()}` }
  const response = await fetch(`${API_BASE}/api/v1/coordinator/onboarding/template.xlsx`, { headers })
  if (!response.ok) throw new Error(`Template download failed (${response.status})`)
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a'); link.href = url; link.download = 'student_onboarding_template.xlsx'; link.click()
  URL.revokeObjectURL(url)
}

export const listAdmin = ({ status = '', department = '', batch = '' } = {}) => {
  const params = new URLSearchParams()
  if (status) params.set('status', status)
  if (department) params.set('department_id', department)
  if (batch) params.set('batch_id', batch)
  const query = params.toString()
  return request(`/api/v1/admin/onboarding/submissions${query ? `?${query}` : ''}`)
}
export const listAdminDepartments = () => request('/api/v1/admin/departments')
export const listAdminBatches = () => request('/api/v1/admin/academic-batches')
export const getAdmin = id => request(`/api/v1/admin/onboarding/submissions/${id}`)
export const beginReview = id => request(`/api/v1/admin/onboarding/submissions/${id}/begin-review`, { method: 'POST' })
export const reviewAction = (id, action, reason) => request(`/api/v1/admin/onboarding/submissions/${id}/${action}`, {
  method: 'POST', body: JSON.stringify({ reason }),
})
export const approve = id => request(`/api/v1/admin/onboarding/submissions/${id}/approve`, { method: 'POST' })
export const listConsolidated = () => request('/api/v1/admin/onboarding/consolidated')
