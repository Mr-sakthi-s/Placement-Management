import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../services/AuthContext.jsx'
export default function ProtectedRoute({roles}) {
  const {user,loading}=useAuth()
  if(loading)return <div className="desktop-loading" role="status">Checking your session…</div>
  if(!user)return <Navigate to="/login" replace/>
  if(!roles.includes(user.role))return <div className="desktop-loading" role="alert">This account does not have desktop access.</div>
  if(user.must_change_password&&window.location.pathname!=='/change-password')return <Navigate to="/change-password" replace/>
  return <Outlet/>
}
