import { apiRequest } from './api.js'

const json = (method, body) => ({ method, body })

export const listBatches = () => apiRequest('/api/v1/admin/academic-batches')
export const createBatch = (payload) => apiRequest('/api/v1/admin/academic-batches', json('POST', payload))
export const updateBatch = (id, payload) => apiRequest(`/api/v1/admin/academic-batches/${id}`, json('PATCH', payload))
export const setBatchStatus = (id, action) => apiRequest(`/api/v1/admin/academic-batches/${id}/${action}`, json('POST', {}))

export const listDepartments = (activeOnly = false) => apiRequest(`/api/v1/admin/departments${activeOnly ? '?active_only=true' : ''}`)
export const createDepartment = (payload) => apiRequest('/api/v1/admin/departments', json('POST', payload))
export const updateDepartment = (id, payload) => apiRequest(`/api/v1/admin/departments/${id}`, json('PATCH', payload))
export const setDepartmentStatus = (id, action) => apiRequest(`/api/v1/admin/departments/${id}/${action}`, json('POST', {}))
export const listCoordinatorAccounts = () => apiRequest('/api/v1/admin/coordinator-accounts')
export const listDepartmentCoordinators = (departmentId) => apiRequest(`/api/v1/admin/departments/${departmentId}/coordinators`)
export const assignCoordinator = (departmentId, coordinatorId) => apiRequest(`/api/v1/admin/departments/${departmentId}/coordinators`, json('POST', { coordinator_id: coordinatorId }))
export const deactivateCoordinatorAssignment = (departmentId, coordinatorId) => apiRequest(`/api/v1/admin/departments/${departmentId}/coordinators/${coordinatorId}/deactivate`, json('POST', {}))

export const listUnassignedStudentAccounts = () => apiRequest('/api/v1/admin/student-accounts/unassigned')
export const listStudents = (status) => apiRequest(`/api/v1/admin/students${status ? `?status=${encodeURIComponent(status)}` : ''}`)
export const assignStudent = (payload) => apiRequest('/api/v1/admin/students', json('POST', payload))
export const updateStudentAssociation = (id, payload) => apiRequest(`/api/v1/admin/students/${id}`, json('PATCH', payload))
export const setStudentStatus = (id, status) => apiRequest(`/api/v1/admin/students/${id}/status`, json('POST', { status }))

export const listMyDepartments = () => apiRequest('/api/v1/coordinator/departments')
export const listMyStudents = (departmentId) => apiRequest(`/api/v1/coordinator/students${departmentId ? `?department_id=${encodeURIComponent(departmentId)}` : ''}`)
