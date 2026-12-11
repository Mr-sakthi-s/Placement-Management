import { useState } from 'react'
import { ArrowRight, GraduationCap, ShieldCheck } from 'lucide-react'
import { Navigate, useNavigate } from 'react-router-dom'
import { useAuth } from '../services/AuthContext.jsx'

export default function Login() {
  const { user, signIn, signOut } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (user) return <Navigate to={user.must_change_password ? '/change-password' : '/'} replace />

  async function submit(event) {
    event.preventDefault(); setError(''); setBusy(true)
    try {
      const account = await signIn(email, password)
      if (account.role !== 'student') { await signOut(); setError('This is not a student account. Use the placement desktop application for staff accounts.'); return }
      navigate(account.must_change_password ? '/change-password' : '/', { replace: true })
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  return <main className="auth-page"><section className="auth-card"><div className="brand auth-brand"><span className="brand-mark"><GraduationCap size={21}/></span><span>Placement<br/><b>Coordination</b></span></div><div className="eyebrow">STUDENT ACCESS</div><h1>Sign in to your portal</h1><p className="auth-copy">Use the college email and password issued by your placement cell.</p>
    <form onSubmit={submit} className="auth-form"><label>College email<input type="email" autoComplete="username" value={email} onChange={e=>setEmail(e.target.value)} required /></label><label>Password<input type="password" autoComplete="current-password" value={password} onChange={e=>setPassword(e.target.value)} required /></label>{error&&<div className="form-error" role="alert">{error}</div>}<button className="primary-button auth-submit" disabled={busy}>{busy?'Signing in…':'Sign in'} <ArrowRight size={16}/></button></form>
    <div className="secure-note"><ShieldCheck size={15}/> Sign-in is verified by the placement API.</div><div className="demo-note"><b>Development demo account</b><span>student@placement.dev</span><span>Password: StudentDemo!2026</span><small>Demo account only. First login requires a password change.</small></div></section></main>
}
