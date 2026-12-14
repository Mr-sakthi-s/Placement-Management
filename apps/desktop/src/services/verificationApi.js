import { apiRequest } from './api.js'

const base = role => role === 'administrator' ? '/api/v1/admin/verifications' : '/api/v1/coordinator/verifications'
export const listVerifications = (role, status = 'pending_review') => apiRequest(`${base(role)}${status ? `?status=${encodeURIComponent(status)}` : ''}`)
export const getVerification = (role, studentId) => apiRequest(`${base(role)}/${studentId}`)
export const reviewVerification = (studentId, payload) => apiRequest(`/api/v1/coordinator/verifications/${studentId}/review`, { method: 'POST', body: payload })
