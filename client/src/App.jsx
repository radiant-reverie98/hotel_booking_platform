import { useEffect, useState } from 'react'
import { request } from './api/backend'
import { Navigate, Route, Routes, useSearchParams } from 'react-router-dom'
import { AuthenticateWithRedirectCallback } from '@clerk/react'
import AdminDashboard from './pages/AdminDashboard'
import PartnerOnboarding from './pages/PartnerOnboarding'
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

function AccessGate({ role, children }) {
  const { configured, isLoaded, isSignedIn, user, getToken } = useAuthState()
  const [access,setAccess]=useState(null)
  useEffect(()=>{
    if(!isSignedIn||!getToken)return
    let active=true
    request(getToken,role==='admin'?'/api/admin/access':'/api/partner/access')
      .then(()=>{if(active)setAccess({userId:user.id,role,allowed:true})})
      .catch(error=>{if(active)setAccess({userId:user.id,role,allowed:false,status:error.status,message:error.message})})
    return()=>{active=false}
  },[getToken,isSignedIn,user?.id,role,user])
  if(configured&&!isLoaded)return <main className="min-h-screen grid place-items-center">Loading CheckInn…</main>
  if(!isSignedIn)return <Navigate to={role==='partner'?'/partner/onboarding':'/login'} replace/>
  if(!access||access.userId!==user.id||access.role!==role)return <main className="min-h-screen grid place-items-center">Verifying access…</main>
  if(!access.allowed&&role==='partner'&&access.status===403)return <Navigate to="/partner/onboarding" replace/>
  if(!access.allowed)return <main className="min-h-screen grid place-items-center"><div role="alert">{access.message}<a className="block text-[#007ACC] mt-3" href="/">Return home</a></div></main>
  return children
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
      <Route path="/admin" element={<AccessGate key="admin" role="admin"><AdminDashboard /></AccessGate>} />
      <Route path="/partner/onboarding" element={<PartnerOnboarding />} />
      <Route path="/partner" element={<AccessGate key="partner" role="partner"><PartnerDashboard /></AccessGate>} />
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
