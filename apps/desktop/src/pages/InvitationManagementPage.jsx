import { useCallback, useEffect, useMemo, useState } from 'react'
import { Check, Clock3, History, Mail, RefreshCw, RotateCw, Search, ShieldCheck, Users } from 'lucide-react'
import * as invitationApi from '../services/invitationApi.js'

function Notice({ children, error = false }) {
  return children ? <div className={`academic-notice${error ? ' is-error' : ''}`} role={error ? 'alert' : 'status'}>{children}</div> : null
}
function Status({ value }) {
  const success = ['sent', 'activated'].includes(value)
  const warning = ['failed', 'account_exists', 'academic_record_inactive'].includes(value)
  return <span className={`academic-status ${success ? 'active' : warning ? 'archived' : 'inactive'}`}>{value.replaceAll('_', ' ')}</span>
}

export default function InvitationManagementPage() {
  const [records,setRecords]=useState([]),[departments,setDepartments]=useState([]),[batches,setBatches]=useState([])
  const [filters,setFilters]=useState({department:'',batch:'',status:'',search:''}),[searchInput,setSearchInput]=useState('')
  const [selected,setSelected]=useState(new Set()),[preview,setPreview]=useState([]),[history,setHistory]=useState(null),[historyFor,setHistoryFor]=useState('')
  const [loading,setLoading]=useState(true),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('')
  const load=useCallback(async()=>{
    setLoading(true)
    try {
      const [rows,deps,years]=await Promise.all([
        invitationApi.listEligible(filters),invitationApi.listDepartments(),invitationApi.listBatches(),
      ])
      setRecords(rows);setDepartments(deps);setBatches(years)
      setSelected(current=>new Set([...current].filter(id=>rows.some(row=>row.onboarding_row_id===id&&row.eligible))))
    } finally { setLoading(false) }
  },[filters])
  const reload=()=>load().catch(e=>setError(e.message))
  useEffect(()=>{load().catch(e=>setError(e.message))},[load])

  const selectedRecords=useMemo(()=>records.filter(row=>selected.has(row.onboarding_row_id)),[records,selected])
  function toggle(id){setSelected(current=>{const next=new Set(current);if(next.has(id))next.delete(id);else next.add(id);return next})}
  function selectVisible(){
    const eligible=records.filter(row=>row.eligible)
    setSelected(current=>eligible.every(row=>current.has(row.onboarding_row_id))
      ? new Set([...current].filter(id=>!eligible.some(row=>row.onboarding_row_id===id)))
      : new Set([...current,...eligible.map(row=>row.onboarding_row_id)]))
  }
  async function sendSelected(){
    if(!selectedRecords.length)return
    setBusy(true);setError('');setMessage('')
    try {
      const results=await invitationApi.issue(selectedRecords.map(row=>row.onboarding_row_id))
      setPreview(results)
      const accepted=results.filter(result=>['sent','previewed'].includes(result.status)).length
      setMessage(`${accepted} of ${results.length} invitation${results.length===1?'':'s'} accepted for delivery or local preview. Review each result below.`)
      setSelected(new Set())
      await load()
    } catch(e){setError(e.message)} finally {setBusy(false)}
  }
  async function retryInvite(row, regenerate=false){
    if(regenerate&&!window.confirm(`Generate a new temporary password for ${row.email} and retry the invitation? This replaces the current temporary password.`))return
    setBusy(true);setError('');setMessage('')
    try {
      const result=await invitationApi.retry(row.invitation_id,regenerate)
      setPreview([result]);setMessage(result.detail||`Invitation status: ${result.status}.`);await load()
    } catch(e){setError(e.message)} finally {setBusy(false)}
  }
  async function showHistory(row){
    setHistoryFor(row.invitation_id);setHistory(null);setError('')
    try{setHistory(await invitationApi.history(row.invitation_id))}catch(e){setError(e.message)}
  }
  function updateFilter(name,value){setSelected(new Set());setFilters(current=>({...current,[name]:value}))}
  function applySearch(event){event.preventDefault();updateFilter('search',searchInput)}

  return <>
    <header className="topbar academic-heading"><div><div className="eyebrow">STUDENT ACCOUNT MANAGEMENT</div><h1>Student invitations</h1><p>Issue accounts only for approved onboarding records. Credentials are sent by the configured email service.</p></div><button className="academic-refresh" onClick={reload} disabled={loading}><RefreshCw size={14}/> Refresh</button></header>
    <Notice error={!!error}>{error}</Notice><Notice>{message}</Notice>
    <div className="invitation-notice"><ShieldCheck size={16}/><span>Temporary passwords are never shown here. Mailpit preview messages are captured locally and are <b>not delivered to students</b>.</span></div>
    <section className="panel academic-table-panel">
      <div className="panel-heading"><div><h2>Approved onboarding records</h2><p>Select eligible students to create accounts and send invitations. Failed delivery retries reuse the same temporary password unless you explicitly regenerate it.</p></div><span className="count-badge">{records.length} records</span></div>
      <div className="invitation-filters">
        <select aria-label="Filter by department" value={filters.department} onChange={e=>updateFilter('department',e.target.value)}><option value="">All departments</option>{departments.map(dep=><option key={dep.id} value={dep.id}>{dep.name}</option>)}</select>
        <select aria-label="Filter by academic batch" value={filters.batch} onChange={e=>updateFilter('batch',e.target.value)}><option value="">All batches</option>{batches.map(batch=><option key={batch.id} value={batch.id}>{batch.name}</option>)}</select>
        <select aria-label="Filter by invitation status" value={filters.status} onChange={e=>updateFilter('status',e.target.value)}><option value="">All invitation statuses</option>{['approved_not_invited','pending','sent','previewed','failed','activated','account_exists','academic_record_inactive'].map(status=><option key={status} value={status}>{status.replaceAll('_',' ')}</option>)}</select>
        <form className="invitation-search" onSubmit={applySearch}><input aria-label="Search by student email or register number" placeholder="Email or register number" value={searchInput} onChange={e=>setSearchInput(e.target.value)}/><button className="academic-secondary"><Search size={14}/> Search</button></form>
      </div>
      {loading?<div className="academic-empty" role="status">Loading approved student records…</div>:records.length===0?<div className="academic-empty">No approved onboarding records match these filters.</div>:<div className="academic-table-wrap"><table className="academic-table"><thead><tr><th><input type="checkbox" aria-label="Select eligible records on this page" checked={records.filter(row=>row.eligible).length>0&&records.filter(row=>row.eligible).every(row=>selected.has(row.onboarding_row_id))} onChange={selectVisible}/></th><th>Student</th><th>Register number</th><th>Department · batch</th><th>Invitation status</th><th>Attempts</th><th>Actions</th></tr></thead><tbody>{records.map(row=><tr key={row.onboarding_row_id}><td><input type="checkbox" aria-label={`Select ${row.email}`} disabled={!row.eligible||busy} checked={selected.has(row.onboarding_row_id)} onChange={()=>toggle(row.onboarding_row_id)}/></td><td><b>{row.student_name||'Name not provided'}</b><small className="invitation-subtext">{row.email}</small></td><td>{row.register_number||'—'}</td><td>{row.department_name}<br/>{row.batch_name}</td><td><Status value={row.status}/>{row.last_error_code&&<small className="invitation-subtext invitation-error">{row.last_error_code.replaceAll('_',' ')}</small>}</td><td>{row.attempt_count}</td><td><div className="invitation-row-actions">{row.invitation_id&&<><button className="academic-secondary" title="View invitation history" onClick={()=>showHistory(row)}><History size={13}/> History</button>{['failed','pending','previewed'].includes(row.status)&&<button className="academic-secondary" disabled={busy} title={row.status==='previewed'?'Retry using the currently configured email mode':'Retry delivery'} onClick={()=>retryInvite(row,false)}><RotateCw size={13}/> Retry</button>}{row.status==='failed'&&<button className="academic-secondary" disabled={busy} onClick={()=>retryInvite(row,true)}><RefreshCw size={13}/> Regenerate & retry</button>}</>}</div></td></tr>)}</tbody></table></div>}
      <div className="invitation-bulk-footer"><span><Users size={14}/> {selected.size} selected</span><button className="desktop-primary" disabled={busy||selected.size===0} onClick={sendSelected}><Mail size={14}/>{busy?'Processing…':'Review and send invitations'}</button></div>
    </section>
    {selectedRecords.length>0&&<section className="panel invitation-review"><div className="panel-heading"><div><h2>Review selected students</h2><p>Each row gets an individual password and delivery attempt.</p></div><button className="academic-secondary" onClick={()=>setSelected(new Set())}>Clear selection</button></div><div className="invitation-review-list">{selectedRecords.map(row=><div key={row.onboarding_row_id}><b>{row.student_name||row.email}</b><span>{row.email}</span><small>{row.department_name} · {row.batch_name}</small></div>)}</div><button className="desktop-primary" disabled={busy} onClick={sendSelected}><Check size={14}/> Create accounts and send</button></section>}
    {preview.length>0&&<section className="panel invitation-results"><div className="panel-heading"><div><h2>Invitation results</h2><p>Delivery status is based on the configured SMTP service response.</p></div></div>{preview.map((result,index)=><div className="invitation-result" key={`${result.onboarding_row_id}-${index}`}><Status value={result.status}/><b>{result.email||'Record'}</b><span>{result.detail}</span></div>)}</section>}
    {historyFor&&<section className="panel invitation-results"><div className="panel-heading"><div><h2>Invitation history</h2><p>Attempts do not contain passwords or SMTP credentials.</p></div><button className="academic-secondary" onClick={()=>{setHistoryFor('');setHistory(null)}}>Close</button></div>{!history?<div className="academic-empty" role="status">Loading invitation history…</div>:<><div className="invitation-result"><Status value={history.status}/><span>{history.attempt_count} attempt{history.attempt_count===1?'':'s'} · created {new Date(history.created_at).toLocaleString()}</span></div>{history.accepted_at&&<div className="invitation-result"><Clock3 size={14}/><span>Accepted by email service {new Date(history.accepted_at).toLocaleString()}</span></div>}{history.attempts.length===0?<div className="academic-empty">No email attempts yet.</div>:history.attempts.map(attempt=><div className="invitation-result" key={attempt.id}><Status value={attempt.outcome}/><span>{new Date(attempt.created_at).toLocaleString()}</span>{attempt.credential_regenerated&&<small>Temporary password regenerated</small>}{attempt.error_code&&<small className="invitation-error">{attempt.error_code.replaceAll('_',' ')}</small>}</div>)}</>}</section>}
    <footer>“Sent” means the configured SMTP server accepted the message. “Previewed” means the local Mailpit inbox accepted it; no external email was delivered.</footer>
  </>
}
