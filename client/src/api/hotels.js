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
