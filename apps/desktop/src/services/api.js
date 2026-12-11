const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000'
const TOKEN_KEY = 'placement_access_token'
export function getToken() { return window.localStorage.getItem(TOKEN_KEY) }
export function saveToken(token) { window.localStorage.setItem(TOKEN_KEY, token) }
export function clearToken() { window.localStorage.removeItem(TOKEN_KEY) }

export async function apiRequest(path, { method='GET', body, auth=true } = {}) {
  const headers = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const token = auth ? getToken() : null
  if (token) headers.Authorization = `Bearer ${token}`
  let response
  try { response = await fetch(`${API_BASE}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }) }
  catch { throw new Error('Could not reach the placement API. Confirm FastAPI is running at the configured API URL.') }
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(payload.detail || `Request failed (${response.status})`)
  return payload
}
export async function login(email,password,expectedRole) {
  const result=await apiRequest('/api/v1/auth/login',{method:'POST',body:{email,password},auth:false})
  if (expectedRole && result.user.role !== expectedRole) {
    const roleName = expectedRole === 'administrator' ? 'administrator' : 'placement coordinator'
    throw new Error(`This account is not a ${roleName} account. Choose the sign-in page for its role.`)
  }
  saveToken(result.access_token)
  return result.user
}
export async function currentUser() { return apiRequest('/api/v1/auth/me') }
export async function logout() { try { await apiRequest('/api/v1/auth/logout',{method:'POST'}) } finally { clearToken() } }
export async function changePassword(current_password,new_password) { return apiRequest('/api/v1/auth/change-password',{method:'POST',body:{current_password,new_password}}) }
