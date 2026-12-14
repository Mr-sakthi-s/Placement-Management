import { apiRequest } from './api.js'

export const getMyProfile = () => apiRequest('/api/v1/student/profile')
export const saveMyProfile = payload => apiRequest('/api/v1/student/profile', { method: 'PUT', body: payload })
export const submitMyProfile = () => apiRequest('/api/v1/student/profile/submit', { method: 'POST', body: {} })
