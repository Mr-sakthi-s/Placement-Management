import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../services/AuthContext.jsx'

export default function ProtectedRoute({ role }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="route-loading" role="status">Checking your session…</div>
  if (!user) return <Navigate to="/login" replace />
  if (user.role !== role) return <div className="route-loading" role="alert">This account is not permitted to use the student portal.</div>
  if (user.must_change_password && window.location.pathname !== '/change-password') return <Navigate to="/change-password" replace />
  return <Outlet />
}
