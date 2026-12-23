import { Navigate, Outlet } from 'react-router-dom'
import { isLoggedIn } from '../api'

export const RequireLogin = () => (isLoggedIn() ? <Outlet /> : <Navigate to="/login" replace />)
