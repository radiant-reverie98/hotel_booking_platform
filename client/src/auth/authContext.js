import { createContext, useContext } from 'react'

export const AuthContext = createContext({
  configured: false,
  user: null,
  isSignedIn: false,
  isLoaded: false,
  login: {},
  registration: {},
})
export const useAuthState = () => useContext(AuthContext)
