const base = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
export async function request(getToken, path, options = {}) {
  const token = await getToken()
  if (!token) throw new Error('Sign in again to continue.')
  const response = await fetch(base + path, { ...options, headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' } })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const error = new Error(typeof data?.detail === 'string' ? data.detail : 'Request failed. Please check your details and try again.')
    error.status = response.status
    throw error
  }
  return data
}
