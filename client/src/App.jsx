import { Navigate, Route, Routes } from 'react-router-dom'
import { AuthenticateWithRedirectCallback } from '@clerk/react'
import PartnerDashboard from './pages/PartnerDashboard'
import SallyWorkspace from './pages/SallyWorkspace'
import LandingPage from './pages/LandingPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import { useAuthState } from './auth/authContext'

function GuestRoute({ children }) {
  const { isSignedIn, isLoaded, configured } = useAuthState()
  if (configured && !isLoaded) return <main className="min-h-screen grid place-items-center">Loading CheckInn…</main>
  return isSignedIn ? <Navigate to="/" replace /> : children
}

function OAuthCallback() {
  const { configured } = useAuthState()
  return configured ? <AuthenticateWithRedirectCallback /> : <Navigate to="/login" replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/partner" element={<PartnerDashboard />} />
      <Route path="/workspace" element={<SallyWorkspace />} />
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<GuestRoute><LoginPage /></GuestRoute>} />
      <Route path="/register" element={<GuestRoute><RegisterPage /></GuestRoute>} />
      <Route path="/signup" element={<Navigate to="/register" replace />} />
      <Route path="/sso-callback" element={<OAuthCallback />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
