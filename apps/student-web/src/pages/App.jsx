import { Navigate, Route, Routes } from 'react-router-dom'
import ProtectedRoute from '../components/ProtectedRoute.jsx'
import { AuthProvider, useAuth } from '../services/AuthContext.jsx'
import StudentLayout from '../layouts/StudentLayout.jsx'
import Login from './Login.jsx'
import ChangePassword from './ChangePassword.jsx'
import { AttendancePage, DrivesPage, NotificationsPage, OverviewPage, ProfilePage } from './StudentPages.jsx'

function PasswordRoute() {
  const { user, loading } = useAuth()
  if (loading) return <div className="route-loading" role="status">Checking your session…</div>
  if (!user) return <Navigate to="/login" replace />
  return <ChangePassword />
}

function AppRoutes() {
  return <Routes>
    <Route path="/login" element={<Login/>}/>
    <Route path="/change-password" element={<PasswordRoute/>}/>
    <Route element={<ProtectedRoute role="student"/>}>
      <Route element={<StudentLayout/>}>
        <Route index element={<OverviewPage/>}/>
        <Route path="profile" element={<ProfilePage/>}/>
        <Route path="drives" element={<DrivesPage/>}/>
        <Route path="attendance" element={<AttendancePage/>}/>
        <Route path="notifications" element={<NotificationsPage/>}/>
      </Route>
    </Route>
    <Route path="*" element={<Navigate to="/" replace/>}/>
  </Routes>
}

export default function App() { return <AuthProvider><AppRoutes/></AuthProvider> }
