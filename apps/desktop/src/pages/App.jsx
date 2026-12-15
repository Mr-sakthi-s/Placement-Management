import { Navigate, Route, Routes } from 'react-router-dom'
import ProtectedRoute from '../components/ProtectedRoute.jsx'
import { AuthProvider, useAuth } from '../services/AuthContext.jsx'
import DesktopLayout, { ComingSoonPage } from '../layouts/DesktopLayout.jsx'
import Dashboard from './Dashboard.jsx'
import Login, { LoginChoice } from './Login.jsx'
import ChangePassword from './ChangePassword.jsx'
import { BatchManagementPage, DepartmentManagementPage, StudentManagementPage } from './AcademicPages.jsx'
import OnboardingPage from './OnboardingPage.jsx'
import InvitationManagementPage from './InvitationManagementPage.jsx'
import VerificationPage from './VerificationPage.jsx'
import ShortlistingPage from './ShortlistingPage.jsx'

function PasswordRoute() {
  const { user, loading } = useAuth()
  if (loading) return <div className="desktop-loading" role="status">Checking your session…</div>
  if (!user) return <Navigate to="/login" replace />
  if (user.role === 'student') return <div className="desktop-loading" role="alert">Student accounts must use the student web portal.</div>
  return <ChangePassword />
}
function Module({ title }) { return <ComingSoonPage title={title} /> }
function AppRoutes() {
  return <Routes>
    <Route path="/login" element={<LoginChoice />} />
    <Route path="/login/admin" element={<Login role="administrator" />} />
    <Route path="/login/coordinator" element={<Login role="coordinator" />} />
    <Route path="/change-password" element={<PasswordRoute />} />
    <Route element={<ProtectedRoute roles={['administrator', 'coordinator']} />}>
      <Route element={<DesktopLayout />}>
        <Route index element={<Dashboard />} />
        <Route path="students" element={<StudentManagementPage />} />
        <Route path="verification" element={<VerificationPage />} />
        <Route path="drives" element={<Module title="Placement drives" />} />
        <Route element={<ProtectedRoute roles={['administrator']} />}>
          <Route path="batches" element={<BatchManagementPage />} />
          <Route path="departments" element={<DepartmentManagementPage />} />
          <Route path="imports" element={<OnboardingPage />} />
          <Route path="invitations" element={<InvitationManagementPage />} />
          <Route path="companies" element={<Module title="Companies" />} />
          <Route path="candidates" element={<ShortlistingPage />} />
          <Route path="attendance" element={<Module title="Attendance" />} />
          <Route path="reports" element={<Module title="Reports" />} />
        </Route>
        <Route element={<ProtectedRoute roles={['coordinator']} />}>
          <Route path="onboarding" element={<OnboardingPage />} />
          <Route path="selection" element={<Module title="Candidate selection" />} />
          <Route path="shortlists" element={<ShortlistingPage />} />
        </Route>
      </Route>
    </Route>
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes>
}
export default function App() { return <AuthProvider><AppRoutes /></AuthProvider> }
