import { apiBaseUrl, apiRequest, getToken } from './api.js'

export const getMyProfile = () => apiRequest('/api/v1/student/profile')
export const saveMyProfile = payload => apiRequest('/api/v1/student/profile', { method: 'PUT', body: payload })
export const submitMyProfile = () => apiRequest('/api/v1/student/profile/submit', { method: 'POST', body: {} })
export const getMyResume = () => apiRequest('/api/v1/student/profile/resume')

export async function uploadMyResume(file) {
  const form = new FormData()
  form.append('resume', file)
  const response = await fetch(`${apiBaseUrl}/api/v1/student/profile/resume`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${getToken()}` },
    body: form,
  })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.detail || `Upload failed (${response.status})`)
  return payload
}

export async function downloadMyResume() {
  const response = await fetch(`${apiBaseUrl}/api/v1/student/profile/resume?download=true`, {
    headers: { Authorization: `Bearer ${getToken()}` },
  })
  if (!response.ok) throw new Error('Could not download the uploaded resume')
  const blob = await response.blob()
  const disposition = response.headers.get('Content-Disposition') || ''
  const match = disposition.match(/filename="?([^";]+)"?/i)
  const filename = match?.[1] || 'resume.pdf'
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
