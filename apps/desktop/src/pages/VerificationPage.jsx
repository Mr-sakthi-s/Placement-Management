import { useCallback, useEffect, useState } from 'react'
import { RefreshCw, ShieldCheck, UserRoundCheck } from 'lucide-react'
import { useAuth } from '../services/AuthContext.jsx'
import * as verificationApi from '../services/verificationApi.js'

const label = value => ({ not_submitted: 'Not submitted', pending_review: 'Pending review', correction_requested: 'Correction requested', approved: 'Approved', rejected: 'Rejected' }[value] || value || 'Not submitted')

export default function VerificationPage() {
  const { user } = useAuth()
  const isCoordinator = user?.role === 'coordinator'
  const [status, setStatus] = useState('pending_review'), [rows, setRows] = useState([]), [selectedId, setSelectedId] = useState(''), [detail, setDetail] = useState(null)
  const [reasons, setReasons] = useState({ profile: '', academic: '' }), [loading, setLoading] = useState(true), [busy, setBusy] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState('')
  const loadRows = useCallback(async () => {
    setLoading(true)
    try { const result = await verificationApi.listVerifications(user?.role, status); setRows(result); setError(''); if (!result.some(row => row.student_id === selectedId)) { setSelectedId(result[0]?.student_id || ''); setDetail(null) } }
    catch (e) { setError(e.message) } finally { setLoading(false) }
  }, [user?.role, status, selectedId])
  useEffect(() => { loadRows() }, [loadRows])
  useEffect(() => {
    if (!selectedId) { setDetail(null); return }
    let active = true
    verificationApi.getVerification(user?.role, selectedId).then(value => { if (active) setDetail(value) }).catch(e => { if (active) setError(e.message) })
    return () => { active = false }
  }, [user?.role, selectedId])

  async function review(section, action) {
    const reason = reasons[section].trim()
    if (action !== 'approved' && !reason) { setError('A reason is required when rejecting or requesting corrections.'); return }
    setBusy(true); setError(''); setNotice('')
    try {
      const updated = await verificationApi.reviewVerification(selectedId, { section, action, reason: reason || null })
      setDetail(updated); setNotice(`${section === 'profile' ? 'Profile' : 'Academic'} information ${label(action).toLowerCase()}.`)
      await loadRows()
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  return <>
    <header className="topbar academic-heading"><div><div className="eyebrow">STUDENT RECORDS</div><h1>Profile verification</h1><p>Review student profile and academic information. Coordinator access is limited to assigned departments.</p></div><button className="academic-refresh" onClick={loadRows} disabled={loading}><RefreshCw size={14}/> Refresh</button></header>
    {error && <div className="academic-notice is-error" role="alert">{error}</div>}{notice && <div className="academic-notice" role="status">{notice}</div>}
    <div className="verification-layout">
      <section className="panel verification-queue"><div className="panel-heading"><div><h2>Submissions</h2><p>{rows.length} student record{rows.length === 1 ? '' : 's'}</p></div></div><label className="verification-filter">Verification status<select value={status} onChange={event => setStatus(event.target.value)}><option value="pending_review">Pending review</option><option value="correction_requested">Correction requested</option><option value="approved">Approved</option><option value="rejected">Rejected</option><option value="not_submitted">Not submitted</option><option value="">All statuses</option></select></label>
        {loading ? <div className="academic-empty">Loading verification list…</div> : rows.length === 0 ? <div className="academic-empty">No records match this status.</div> : <div className="verification-record-list">{rows.map(row => <button type="button" key={row.student_id} className={`verification-record${row.student_id === selectedId ? ' selected' : ''}`} onClick={() => setSelectedId(row.student_id)}><b>{row.full_name}</b><span>{row.register_number || 'Register number not set'} · {row.department_name}</span><small>{row.academic_batch_name}</small><div><em>Profile: {label(row.profile_status)}</em><em>Academic: {label(row.academic_status)}</em></div></button>)}</div>}
      </section>
      <section className="panel verification-detail"><div className="panel-heading"><div><h2>{detail?.full_name || 'Student details'}</h2><p>{detail ? `${detail.email} · ${detail.department_name} · ${detail.academic_batch_name}` : 'Select a submission to review.'}</p></div><UserRoundCheck size={20}/></div>
        {!detail ? <div className="academic-empty">Student profile and academic details will appear here.</div> : <>
          <div className="verification-identity"><span>Register number<strong>{detail.register_number || '—'}</strong></span><span>Phone<strong>{detail.phone || '—'}</strong></span><span>Profile completion<strong>{detail.profile_completion_percent}%</strong></span></div>
          <ReviewSection title="Profile details" status={detail.profile_status} details={[["Skills",detail.skills],["Programming languages",detail.programming_languages],["Certifications",detail.certifications],["Projects",detail.projects],["Internships",detail.internships]]} reason={reasons.profile} onReason={value=>setReasons(current=>({...current,profile:value}))} onReview={action=>review('profile',action)} enabled={isCoordinator && detail.profile_status==='pending_review' && !busy}/>
          {detail.profile_correction_reason && <p className="verification-correction"><b>Latest profile correction request:</b> {detail.profile_correction_reason}</p>}
          <section className="verification-academic"><div className="verification-section-heading"><h3>Academic information</h3><span>{label(detail.academic_status)}</span></div><div className="verification-identity"><span>CGPA<strong>{detail.cgpa ?? '—'}</strong></span><span>Active backlogs<strong>{detail.active_backlogs}</strong></span><span>Total backlogs<strong>{detail.total_backlogs}</strong></span></div><div className="academic-table-wrap"><table className="academic-table"><thead><tr><th>Semester</th><th>GPA</th><th>Active backlogs</th><th>Total backlogs</th></tr></thead><tbody>{detail.semester_results.map(item=><tr key={item.semester_number}><td>{item.semester_number}</td><td>{item.gpa ?? '—'}</td><td>{item.active_backlogs}</td><td>{item.total_backlogs}</td></tr>)}</tbody></table>{detail.semester_results.length===0 && <div className="academic-empty">No semester-level results entered.</div>}</div><label className="verification-reason">Reason for correction or rejection<textarea rows="2" value={reasons.academic} onChange={event=>setReasons(current=>({...current,academic:event.target.value}))} placeholder="Required for correction requests and rejection"/></label>{isCoordinator && detail.academic_status==='pending_review' && <ReviewButtons onReview={action=>review('academic',action)} busy={busy} reason={reasons.academic}/>}</section>
          {detail.academic_correction_reason && <p className="verification-correction"><b>Latest academic correction request:</b> {detail.academic_correction_reason}</p>}
          <section className="verification-history"><h3>Verification history</h3>{detail.history.length===0 ? <div className="academic-empty">No review actions recorded yet.</div> : detail.history.map(action=><article key={action.id}><b>{action.section} · {label(action.action)}</b><span>{action.actor_name} · {new Date(action.created_at).toLocaleString()}</span>{action.reason && <p>{action.reason}</p>}</article>)}</section>
          {!isCoordinator && <div className="academic-notice"><ShieldCheck size={15}/> Administrator view is read-only; coordinators perform verification actions.</div>}
        </>}
      </section>
    </div>
  </>
}

function ReviewSection({ title, status, details, reason, onReason, onReview, enabled }) {
  return <section className="verification-profile"><div className="verification-section-heading"><h3>{title}</h3><span>{label(status)}</span></div><div className="verification-detail-grid">{details.map(([name,value])=><div key={name}><b>{name}</b><p>{value || '—'}</p></div>)}</div>{enabled && <><label className="verification-reason">Reason for correction or rejection<textarea rows="2" value={reason} onChange={event=>onReason(event.target.value)} placeholder="Required for correction requests and rejection"/></label><ReviewButtons onReview={onReview} busy={false} reason={reason}/></>}</section>
}

function ReviewButtons({ onReview, busy, reason }) {
  return <div className="verification-actions"><button type="button" className="primary-button" disabled={busy} onClick={()=>onReview('approved')}>Approve</button><button type="button" className="secondary-button" disabled={busy || !reason.trim()} onClick={()=>onReview('correction_requested')}>Request corrections</button><button type="button" className="secondary-button" disabled={busy || !reason.trim()} onClick={()=>onReview('rejected')}>Reject</button></div>
}
