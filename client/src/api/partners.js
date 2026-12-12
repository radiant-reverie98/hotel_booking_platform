const baseUrl = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')

export async function partnerRequest(getToken, path = '', options = {}) {
  const token = await getToken()
  if (!token) throw new Error('Your session has expired. Please sign in again.')
  const response = await fetch(`${baseUrl}/api/partners/onboarding/me${path}`, {
    ...options,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    throw new Error(typeof detail === 'string' ? detail : Array.isArray(detail) ? detail.map(item => item.msg).join('; ') : 'Unable to connect to the partner service. Try again.')
  }
  return data
}
