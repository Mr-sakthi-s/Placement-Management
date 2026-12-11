import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { Bell, BriefcaseBusiness, CalendarCheck, CircleUserRound, FileText, GraduationCap, LogOut, ShieldCheck } from 'lucide-react'
import { useAuth } from '../services/AuthContext.jsx'

const links = [
  ['Overview', '/', CircleUserRound], ['My profile', '/profile', FileText], ['Placement drives', '/drives', BriefcaseBusiness],
  ['Attendance', '/attendance', CalendarCheck], ['Notifications', '/notifications', Bell],
]

export default function StudentLayout() {
  const { user, signOut } = useAuth()
  const navigate = useNavigate()
  async function handleSignOut() { await signOut(); navigate('/login', { replace: true }) }
  return <div className="app-shell"><aside className="sidebar"><div className="brand"><span className="brand-mark"><GraduationCap size={21}/></span><span>Placement<br/><b>Coordination</b></span></div><div className="side-label">STUDENT PORTAL</div><nav aria-label="Student navigation">{links.map(([label,path,Icon])=><NavLink key={path} to={path} end={path==='/'} className={({isActive})=>`nav-item${isActive?' active':''}`}><Icon size={18}/>{label}</NavLink>)}</nav><button className="sidebar-logout" onClick={handleSignOut}><LogOut size={16}/>Sign out</button><div className="sidebar-bottom"><ShieldCheck size={17}/><span>{user?.email}<small>Student account</small></span></div></aside><main className="main-content"><Outlet/></main></div>
}
