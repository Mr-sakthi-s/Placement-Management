import { useState } from 'react'
import { ArrowRight, KeyRound } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../services/AuthContext.jsx'

export default function ChangePassword() {
  const { updatePassword } = useAuth()
  const navigate = useNavigate()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(event) {
    event.preventDefault(); setError('')
    if (next !== confirm) { setError('The new password entries do not match.'); return }
    setBusy(true)
    try { await updatePassword(current, next); navigate('/', { replace: true }) }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  return <main className="auth-page"><section className="auth-card"><span className="feature-icon"><KeyRound size={19}/></span><div className="eyebrow">ACCOUNT SECURITY</div><h1>Change your password</h1><p className="auth-copy">Set a new password to continue. Use at least 12 characters.</p><form className="auth-form" onSubmit={submit}><label>Current password<input type="password" value={current} onChange={e=>setCurrent(e.target.value)} required autoComplete="current-password"/></label><label>New password<input type="password" value={next} onChange={e=>setNext(e.target.value)} required minLength={12} autoComplete="new-password"/></label><label>Confirm new password<input type="password" value={confirm} onChange={e=>setConfirm(e.target.value)} required minLength={12} autoComplete="new-password"/></label>{error&&<div className="form-error" role="alert">{error}</div>}<button className="primary-button auth-submit" disabled={busy}>{busy?'Updating…':'Update password'}<ArrowRight size={16}/></button></form></section></main>
}
