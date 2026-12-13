import { useEffect, useState } from 'react'

const base = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')

export function useHotels() {
  const [state, setState] = useState({ hotels: [], loading: true, error: '' })
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const hotels = []
        for (let offset = 0; ; offset += 100) {
          const response = await fetch(base + '/api/hotels?limit=100&offset=' + offset, { signal: controller.signal })
          if (!response.ok) throw new Error('Could not load hotels. Please check the backend.')
          const page = await response.json()
          hotels.push(...page)
          if (page.length < 100) break
        }
        if (!controller.signal.aborted) setState({ hotels, loading: false, error: '' })
      } catch (error) {
        if (!controller.signal.aborted) setState({ hotels: [], loading: false, error: error.message })
      }
    }
    load()
    return () => controller.abort()
  }, [])
  return state
}

export function useTrendingHotels() {
  const [state, setState] = useState({ hotels: [], mode: 'explore', loading: true, error: '' })
  useEffect(() => {
    const controller = new AbortController()
    let running = false
    async function refresh() {
      if (running || controller.signal.aborted) return
      running = true
      try {
        const response = await fetch(base + '/api/hotels/trending?limit=6', { signal: controller.signal, cache: 'no-store' })
        if (!response.ok) throw new Error('Could not load hotels. Please check the backend.')
        const data = await response.json()
        if (!controller.signal.aborted) setState({ ...data, loading: false, error: '' })
      } catch (error) {
        if (!controller.signal.aborted) setState({ hotels: [], mode: 'explore', loading: false, error: error.message })
      } finally { running = false }
    }
    refresh()
    const timer = setInterval(refresh, 60000)
    window.addEventListener('focus', refresh)
    return () => { controller.abort(); clearInterval(timer); window.removeEventListener('focus', refresh) }
  }, [])
  return state
}

export async function recordHotelEngagement(getToken, hotelId, kind) {
  if (!getToken) return
  try {
    const token = await getToken()
    if (!token) return
    await fetch(base + '/api/hotels/' + hotelId + '/engagement', {
      method: 'POST',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ kind }),
      keepalive: true,
    })
  } catch { /* Engagement does not block browsing. */ }
}
