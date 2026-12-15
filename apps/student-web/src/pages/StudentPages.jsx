import { useEffect, useState } from 'react'
import { ArrowRight, Bell, BriefcaseBusiness, CalendarCheck, CheckCircle2, CircleHelp, FileText, GraduationCap, ShieldCheck, Upload } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAuth } from '../services/AuthContext.jsx'
import * as profileApi from '../services/profileApi.js'

function PageHeading({ eyebrow, title, description }) { return <header className="page-heading"><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></header> }
function Unavailable({ title, detail }) { return <section className="unavailable-panel"><span className="feature-icon"><CircleHelp size={18}/></span><div><b>{title}</b><p>{detail}</p></div></section> }
function StatusTag({ children }) { return <span className="status-pill"><span/>{children}</span> }

export function OverviewPage() {
  const { user } = useAuth()
  const [profile, setProfile] = useState(null)
  useEffect(() => { profileApi.getMyProfile().then(setProfile).catch(() => {}) }, [])
  const cards = [
    { icon: FileText, title: 'My profile', detail: 'Complete your details and submit them for academic verification.', to: '/profile', action: 'Open profile' },
    { icon: BriefcaseBusiness, title: 'Placement drives', detail: 'Eligible opportunities will appear here when drive services are connected.', to: '/drives', action: 'View drives' },
    { icon: CalendarCheck, title: 'Attendance', detail: 'Your placement drive attendance history will be available here.', to: '/attendance', action: 'View attendance' },
  ]
  return <><header className="topbar"><div><div className="eyebrow">STUDENT WORKSPACE</div><h1>Welcome{user?.full_name ? `, ${user.full_name}` : ''}</h1><p>Your placement information and next steps in one place.</p></div><Link className="icon-button icon-link" aria-label="Notifications" title="Notifications" to="/notifications"><Bell size={19}/></Link></header>
    <section className="welcome-panel"><div><div className="eyebrow light">ACADEMIC CAREER SERVICES</div><h2>Your placement journey,<br/>in one place.</h2><p>Manage your profile, track academic verification, and stay updated on opportunities from your placement cell.</p><Link className="primary-button button-link" to="/profile">Complete your profile <ArrowRight size={16}/></Link></div><div className="welcome-icon"><GraduationCap size={58}/></div></section>
    <section className="section-heading"><div><h2>Your placement overview</h2><p>Profile and academic verification reflect your latest saved records.</p></div><StatusTag>{profile ? 'Profile connected' : 'Loading profile'}</StatusTag></section>
    <section className="summary-grid"><article className="summary-tile"><span>Profile completion</span><strong>{profile ? `${profile.profile_completion_percent}%` : '—'}</strong><small>{profile ? 'Saved profile information' : 'Profile is loading'}</small></article><article className="summary-tile"><span>Profile verification</span><strong className="summary-text">{profile ? profile.profile_status.replaceAll('_', ' ') : '—'}</strong><small>{profile?.profile_correction_reason || 'Profile review status'}</small></article><article className="summary-tile"><span>Academic verification</span><strong className="summary-text">{profile ? profile.academic_status.replaceAll('_', ' ') : '—'}</strong><small>{profile?.academic_correction_reason || 'Academic review status'}</small></article><article className="summary-tile"><span>Relevant placement drives</span><strong>—</strong><small>Drive eligibility API not available yet</small></article></section>
    <section className="section-heading compact-heading"><div><h2>Quick access</h2><p>Go to a student portal section.</p></div></section><section className="feature-grid">{cards.map(({icon:Icon,title,detail,to,action})=><article className="feature-card" key={title}><div className="feature-icon"><Icon size={19}/></div><h3>{title}</h3><p>{detail}</p><Link className="muted-link action-link" to={to}>{action}<ArrowRight size={14}/></Link></article>)}</section>
    <Unavailable title="Notifications are not connected yet" detail="Profile verification messages and placement announcements will display here after the notification API is implemented."/><footer>Placement Coordination System <span>•</span> Student access</footer></>
}

export function ProfilePage() {
  const { user } = useAuth()
  const empty = { full_name: '', phone: '', skills: '', programming_languages: '', certifications: '', projects: '', internships: '', cgpa: '', tenth_percent: '', twelfth_percent: '', diploma_percent: '', active_backlogs: '0', total_backlogs: '0', semester_results: [] }
  const [draft, setDraft] = useState(empty), [record, setRecord] = useState(null), [resume, setResume] = useState(null)
  const [loading, setLoading] = useState(true), [busy, setBusy] = useState(false), [notice, setNotice] = useState(''), [error, setError] = useState('')
  async function load() {
    setLoading(true)
    try {
      const result = await profileApi.getMyProfile()
      setRecord(result)
      setDraft({ ...empty, ...result, cgpa: result.cgpa ?? '', tenth_percent: result.tenth_percent ?? '', twelfth_percent: result.twelfth_percent ?? '', diploma_percent: result.diploma_percent ?? '', active_backlogs: String(result.active_backlogs), total_backlogs: String(result.total_backlogs), semester_results: result.semester_results.map(item => ({ ...item, gpa: item.gpa ?? '' })) })
      try { setResume(await profileApi.getMyResume()) } catch { setResume(null) }
      setError('')
    } catch (e) { setError(e.message) } finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])
  function change(event) { setDraft(current => ({ ...current, [event.target.name]: event.target.value })) }
  function changeSemester(index, field, value) { setDraft(current => ({ ...current, semester_results: current.semester_results.map((item, row) => row === index ? { ...item, [field]: value } : item) })) }
  async function uploadResume(event) {
    const file = event.target.files?.[0]
    if (!file) return
    if (file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf')) {
      setError('Only PDF resume files are accepted.')
      return
    }
    setBusy(true); setError(''); setNotice('')
    try {
      const uploaded = await profileApi.uploadMyResume(file)
      setResume(uploaded)
      setNotice('Resume uploaded and text extracted successfully.')
    } catch (e) { setError(e.message) } finally { setBusy(false); event.target.value = '' }
  }
  function addSemester() { if (draft.semester_results.length < 12) setDraft(current => ({ ...current, semester_results: [...current.semester_results, { semester_number: current.semester_results.length + 1, gpa: '', active_backlogs: 0, total_backlogs: 0 }] })) }
  async function save(submit = false) {
    setBusy(true); setError(''); setNotice('')
    try {
      const payload = { ...draft, cgpa: draft.cgpa === '' ? null : Number(draft.cgpa), tenth_percent: draft.tenth_percent === '' ? null : Number(draft.tenth_percent), twelfth_percent: draft.twelfth_percent === '' ? null : Number(draft.twelfth_percent), diploma_percent: draft.diploma_percent === '' ? null : Number(draft.diploma_percent), active_backlogs: Number(draft.active_backlogs), total_backlogs: Number(draft.total_backlogs), semester_results: draft.semester_results.map(item => ({ ...item, semester_number: Number(item.semester_number), gpa: item.gpa === '' ? null : Number(item.gpa), active_backlogs: Number(item.active_backlogs), total_backlogs: Number(item.total_backlogs) })) }
      let updated = await profileApi.saveMyProfile(payload)
      if (submit) updated = await profileApi.submitMyProfile()
      setRecord(updated)
      setDraft(current => ({ ...current, ...updated, cgpa: updated.cgpa ?? '', active_backlogs: String(updated.active_backlogs), total_backlogs: String(updated.total_backlogs), semester_results: updated.semester_results.map(item => ({ ...item, gpa: item.gpa ?? '' })) }))
      setNotice(submit ? 'Your profile and academic information were submitted for coordinator review.' : 'Draft saved.')
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  const statusLabel = value => ({ not_submitted: 'Not submitted', pending_review: 'Pending review', correction_requested: 'Correction requested', approved: 'Approved', rejected: 'Rejected' }[value] || value)
  if (loading) return <><PageHeading eyebrow="STUDENT WORKSPACE / PROFILE" title="My profile" description="Enter your personal, academic, and professional details."/><section className="unavailable-panel">Loading your saved profile…</section></>
  return <><PageHeading eyebrow="STUDENT WORKSPACE / PROFILE" title="My profile" description="Update your details and track academic verification."/>
    {error && <div className="notice-banner is-error" role="alert"><div><b>Could not load or save the profile</b><span>{error}</span></div></div>}
    {notice && <div className="notice-banner" role="status"><ShieldCheck size={17}/><div><b>{notice}</b><span>Your information is stored with your student account.</span></div></div>}
    {record && <><section className="section-heading"><div><h2>Profile completion</h2><p>{record.profile_completion_percent}% complete</p></div><StatusTag>{statusLabel(record.profile_status)}</StatusTag></section><div className="profile-progress"><div style={{ width: `${record.profile_completion_percent}%` }}/></div><section className="profile-status-grid"><article className="quiet-card"><ShieldCheck size={18}/><div><b>Profile verification · {statusLabel(record.profile_status)}</b>{record.profile_correction_reason && <p>Coordinator: {record.profile_correction_reason}</p>}</div></article><article className="quiet-card"><ShieldCheck size={18}/><div><b>Academic verification · {statusLabel(record.academic_status)}</b>{record.academic_correction_reason && <p>Coordinator: {record.academic_correction_reason}</p>}</div></article></section></>}
    <form className="profile-form" onSubmit={event => { event.preventDefault(); save(false) }}><section className="form-section"><h2>Personal information</h2><div className="form-grid"><Field label="Full name" name="full_name" value={draft.full_name} onChange={change} required/><Field label="Register number" value={record?.register_number || ''} readOnly/><Field label="College email" value={record?.email || user?.email || ''} readOnly/><Field label="Phone number" name="phone" value={draft.phone || ''} onChange={change} required/><Field label="Department" value={record?.department_name || ''} readOnly/><Field label="Academic batch" value={record?.academic_batch_name || ''} readOnly/></div></section>
      <section className="form-section"><h2>Academic information</h2><div className="form-grid"><Field label="Current CGPA" name="cgpa" type="number" min="0" max="10" step="0.01" value={draft.cgpa} onChange={change}/><Field label="10th %" name="tenth_percent" type="number" min="0" max="100" step="0.01" value={draft.tenth_percent} onChange={change}/><Field label="12th %" name="twelfth_percent" type="number" min="0" max="100" step="0.01" value={draft.twelfth_percent} onChange={change}/><Field label="Diploma %" name="diploma_percent" type="number" min="0" max="100" step="0.01" value={draft.diploma_percent} onChange={change}/><Field label="Active backlogs" name="active_backlogs" type="number" min="0" max="100" value={draft.active_backlogs} onChange={change}/><Field label="Total backlogs" name="total_backlogs" type="number" min="0" max="100" value={draft.total_backlogs} onChange={change}/></div><div className="semester-heading"><h3>Semester results</h3><button type="button" className="secondary-button" onClick={addSemester} disabled={draft.semester_results.length >= 12}>Add semester</button></div>{draft.semester_results.map((semester,index)=><div className="semester-row" key={index}><Field label="Semester" type="number" min="1" max="12" value={semester.semester_number} onChange={e=>changeSemester(index,'semester_number',e.target.value)}/><Field label="GPA" type="number" min="0" max="10" step="0.01" value={semester.gpa} onChange={e=>changeSemester(index,'gpa',e.target.value)}/><Field label="Active backlogs" type="number" min="0" max="100" value={semester.active_backlogs} onChange={e=>changeSemester(index,'active_backlogs',e.target.value)}/><Field label="Total backlogs" type="number" min="0" max="100" value={semester.total_backlogs} onChange={e=>changeSemester(index,'total_backlogs',e.target.value)}/><button type="button" className="secondary-button" onClick={()=>setDraft(current=>({...current,semester_results:current.semester_results.filter((_,row)=>row!==index)}))}>Remove</button></div>)}</section>
      <section className="form-section"><h2>Professional information</h2><div className="form-grid"><Field label="Technical skills" name="skills" value={draft.skills || ''} onChange={change} placeholder="Separate skills with commas"/><Field label="Programming languages" name="programming_languages" value={draft.programming_languages || ''} onChange={change}/><Field label="Certifications" name="certifications" value={draft.certifications || ''} onChange={change}/><Field label="Projects" name="projects" value={draft.projects || ''} onChange={change}/><Field label="Internship experience" name="internships" value={draft.internships || ''} onChange={change}/></div><label className="field-label upload-field">Resume PDF<span className="upload-placeholder"><Upload size={16}/><span><b>{resume?.original_filename || 'Choose a PDF resume'}</b>{resume && <small>Uploaded {new Date(resume.uploaded_at).toLocaleString()} · {(resume.file_size_bytes / 1024).toFixed(1)} KB</small>}</span><input type="file" accept="application/pdf,.pdf" onChange={uploadResume} disabled={busy}/></span>{resume && <button type="button" className="secondary-button" onClick={() => profileApi.downloadMyResume().catch(e => setError(e.message))}>Download resume</button>}</label></section>
      <div className="form-actions"><button type="submit" className="secondary-button" disabled={busy}>Save draft</button><button type="button" className="primary-button" disabled={busy} onClick={()=>save(true)}>Submit for verification <ArrowRight size={15}/></button></div>
    </form>{record?.history?.length > 0 && <section className="form-section verification-history"><h2>Verification history</h2>{record.history.map(item=><article key={item.id}><b>{item.section} · {statusLabel(item.action)}</b><span>{item.actor_name} · {new Date(item.created_at).toLocaleString()}</span>{item.reason && <p>{item.reason}</p>}</article>)}</section>}<footer>Placement Coordination System <span>•</span> Student access</footer></>
}

function Field({ label, name, value, onChange, type='text', readOnly=false, ...props }) { return <label className="field-label">{label}<input type={type} name={name} value={value} onChange={onChange} readOnly={readOnly} {...props}/></label> }

export function DrivesPage() { return <><PageHeading eyebrow="STUDENT WORKSPACE / OPPORTUNITIES" title="Placement drives" description="Review available opportunities and your application status."/><Unavailable title="Placement drive data is not available yet" detail="The backend does not yet provide drive details, student eligibility, company information, or application status. No demo drives are being shown."/><div className="quiet-card"><BriefcaseBusiness size={19}/><div><b>What will appear here</b><p>Company and role details, drive date, departments, mandatory criteria, eligibility result, and your application status.</p></div></div><footer>Placement Coordination System <span>•</span> Student access</footer></> }
export function AttendancePage() { return <><PageHeading eyebrow="STUDENT WORKSPACE / ATTENDANCE" title="Attendance" description="Review your recorded attendance for placement activities."/><Unavailable title="Attendance history is not available yet" detail="Attendance records and drive details will be shown after the attendance API is implemented."/><section className="qr-preview"><div className="feature-icon"><CalendarCheck size={19}/></div><div><h2>QR attendance</h2><p>Dynamic QR scanning will be enabled when attendance sessions are available from the API. This portal does not currently scan or submit QR codes.</p><button className="secondary-button" disabled title="QR session and attendance APIs are not implemented">QR scanning · unavailable</button></div></section><footer>Placement Coordination System <span>•</span> Student access</footer></> }
export function NotificationsPage() { return <><PageHeading eyebrow="STUDENT WORKSPACE / UPDATES" title="Notifications" description="Important placement-cell updates for your account."/><Unavailable title="There are no notification services connected" detail="Profile verification updates, drive announcements, and placement-cell messages will show here once the notifications API is implemented."/><section className="quiet-card"><Bell size={19}/><div><b>Notification categories</b><p>Academic profile status · Placement drive announcements · Important placement-cell messages</p></div></section><footer>Placement Coordination System <span>•</span> Student access</footer></> }
