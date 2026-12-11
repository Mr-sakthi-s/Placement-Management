import { useState } from 'react'
import { ArrowRight, KeyRound } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../services/AuthContext.jsx'
export default function ChangePassword(){
  const {updatePassword}=useAuth(),navigate=useNavigate()
  const [current,setCurrent]=useState(''),[next,setNext]=useState(''),[confirm,setConfirm]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false)
  async function submit(event){event.preventDefault();setError('');if(next!==confirm){setError('The new password entries do not match.');return}setBusy(true);try{await updatePassword(current,next);navigate('/',{replace:true})}catch(e){setError(e.message)}finally{setBusy(false)}}
  return <main className="desktop-auth-page"><section className="desktop-auth-card"><span className="desktop-key"><KeyRound size={18}/></span><div className="eyebrow">ACCOUNT SECURITY</div><h1>Change your password</h1><p>Use at least 12 characters to continue.</p><form className="desktop-auth-form" onSubmit={submit}><label>Current password<input type="password" value={current} onChange={e=>setCurrent(e.target.value)} required autoComplete="current-password"/></label><label>New password<input type="password" value={next} onChange={e=>setNext(e.target.value)} minLength={12} required autoComplete="new-password"/></label><label>Confirm new password<input type="password" value={confirm} onChange={e=>setConfirm(e.target.value)} minLength={12} required autoComplete="new-password"/></label>{error&&<div className="desktop-error" role="alert">{error}</div>}<button className="desktop-primary" disabled={busy}>{busy?'Updating…':'Update password'}<ArrowRight size={16}/></button></form></section></main>
}
