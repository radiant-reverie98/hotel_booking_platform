import { ClerkProvider, useUser, useAuth } from '@clerk/react'
import { useSignIn, useSignUp } from '@clerk/react/legacy'
import { AuthContext } from './authContext'

const publishableKey = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY?.trim()

function ClerkBridge({ children }) {
  const userState = useUser()
  const { getToken } = useAuth()
  const login = useSignIn()
  const registration = useSignUp()
  return (
    <AuthContext.Provider value={{ ...userState, configured: true, getToken, login, registration }}>
      {children}
    </AuthContext.Provider>
  )
}

export default function AuthProvider({ children }) {
  if (!publishableKey || !/^pk_(test|live)_/.test(publishableKey)) return children
  return (
    <ClerkProvider publishableKey={publishableKey} signInUrl="/login" signUpUrl="/register">
      <ClerkBridge>{children}</ClerkBridge>
    </ClerkProvider>
  )
}
