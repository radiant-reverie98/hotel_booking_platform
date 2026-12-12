import { Navigate, Route, Routes, useSearchParams } from 'react-router-dom'
import { AuthenticateWithRedirectCallback } from '@clerk/react'
import AdminDashboard from './pages/AdminDashboard'
import PartnerOnboarding, { hasDemoApplication } from './pages/PartnerOnboarding'
import PartnerDashboard from './pages/PartnerDashboard'
import SallyWorkspace from './pages/SallyWorkspace'
import LandingPage from './pages/LandingPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import { useAuthState } from './auth/authContext'

function GuestRoute({ children, destination = '/' }) {
  const { isSignedIn, isLoaded, configured } = useAuthState()
  if (configured && !isLoaded) return <main className="min-h-screen grid place-items-center">Loading CheckInn…</main>
  return isSignedIn ? <Navigate to={destination} replace /> : children
}

function PartnerRoute() {
  const { configured, isLoaded, isSignedIn, user } = useAuthState()
  if (configured && !isLoaded) return <main className="min-h-screen grid place-items-center">Loading CheckInn…</main>
  return isSignedIn && hasDemoApplication(user?.id) ? <PartnerDashboard key={user.id} /> : <Navigate to="/partner/onboarding" replace />
}

function OAuthCallback() {
  const { configured } = useAuthState()
  return configured ? <AuthenticateWithRedirectCallback /> : <Navigate to="/login" replace />
}

export default function App() {
  const [params] = useSearchParams()
  const destination = params.get('intent') === 'partner' ? '/partner/onboarding' : '/'
  return (
    <Routes>
      <Route path="/admin" element={<AdminDashboard />} />
      <Route path="/partner/onboarding" element={<PartnerOnboarding />} />
      <Route path="/partner" element={<PartnerRoute />} />
      <Route path="/workspace" element={<SallyWorkspace />} />
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<GuestRoute destination={destination}><LoginPage /></GuestRoute>} />
      <Route path="/register" element={<GuestRoute destination={destination}><RegisterPage /></GuestRoute>} />
      <Route path="/signup" element={<Navigate to="/register" replace />} />
      <Route path="/sso-callback" element={<OAuthCallback />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
