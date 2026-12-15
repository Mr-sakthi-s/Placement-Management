import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Download, FileSpreadsheet, RefreshCw, Search, Sparkles } from 'lucide-react'
import { useAuth } from '../services/AuthContext.jsx'
import * as shortlisting from '../services/shortlistingApi.js'

const EMPTY_CRITERIA = {
  min_tenth_percent: '',
  min_twelfth_percent: '',
  min_diploma_percent: '',
  min_ug_cgpa: '',
  max_active_backlogs: '',
  max_total_backlogs: '',
  allowed_departments: '',
  allowed_batches: '',
  required_skills: '',
  unplaced_only: false,
  allowed_placed_companies: '',
  jd_text: '',
}

function csv(value) {
  return String(value || '').split(',').map(item => item.trim()).filter(Boolean)
}

function criteriaForm(criteria = {}) {
  return {
    min_tenth_percent: criteria.min_tenth_percent ?? '',
    min_twelfth_percent: criteria.min_twelfth_percent ?? '',
    min_diploma_percent: criteria.min_diploma_percent ?? '',
    min_ug_cgpa: criteria.min_ug_cgpa ?? '',
    max_active_backlogs: criteria.max_active_backlogs ?? '',
    max_total_backlogs: criteria.max_total_backlogs ?? '',
    allowed_departments: (criteria.allowed_departments || []).join(', '),
    allowed_batches: (criteria.allowed_batches || []).join(', '),
    required_skills: (criteria.required_skills || []).join(', '),
    unplaced_only: Boolean(criteria.unplaced_only),
    allowed_placed_companies: (criteria.allowed_placed_companies || []).join(', '),
    jd_text: criteria.jd_text || '',
  }
}

function numericValue(value) {
  return value === '' ? undefined : Number(value)
}

function shortDate(value) {
  return value ? new Date(value).toLocaleString() : ''
}

function PageHeader({ title, description, action }) {
  return <header className="topbar academic-heading">
    <div><div className="eyebrow">MODULE 6 · CANDIDATE SHORTLISTING</div><h1>{title}</h1><p>{description}</p></div>
    {action}
  </header>
}

function Notice({ children, error = false }) {
  return children ? <div className={`academic-notice${error ? ' is-error' : ''}`} role={error ? 'alert' : 'status'}>{children}</div> : null
}

function CriteriaText({ label, value, onChange, placeholder }) {
  return <label>{label}<input value={value} onChange={event => onChange(event.target.value)} placeholder={placeholder} /></label>
}

function studentRows(run) {
  return run?.results || []
}

export default function ShortlistingPage() {
  const { user } = useAuth()
  const role = user?.role === 'coordinator' ? 'coordinator' : 'administrator'
  const [runs, setRuns] = useState([])
  const [activeRun, setActiveRun] = useState(null)
  const [criteria, setCriteria] = useState(EMPTY_CRITERIA)
  const [jdFile, setJdFile] = useState(null)
  const [candidateFile, setCandidateFile] = useState(null)
  const [title, setTitle] = useState('')
  const [company, setCompany] = useState('')
  const [jobTitle, setJobTitle] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [search, setSearch] = useState('')
  const eligibilityRef = useRef(null)

  const loadRuns = useCallback(async () => {
    setLoading(true)
    try {
      const result = await shortlisting.listShortlists(role)
      setRuns(result)
      setActiveRun(current => current ? result.find(run => run.id === current.id) || result[0] || null : result[0] || null)
      setError('')
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setLoading(false)
    }
  }, [role])

  useEffect(() => { loadRuns() }, [loadRuns])

  const visibleResults = useMemo(() => {
    const value = search.trim().toLowerCase()
    const results = studentRows(activeRun)
    if (!value) return results
    return results.filter(item => [
      item.full_name, item.email, item.register_number, item.department_name, item.batch_name,
      ...(item.matched_skills || []), ...(item.missing_skills || []),
    ].some(field => String(field || '').toLowerCase().includes(value)))
  }, [activeRun, search])

  function setField(name, value) {
    setCriteria(current => ({ ...current, [name]: value }))
  }

  async function parseCriteria(event) {
    event.preventDefault()
    setBusy(true); setError(''); setMessage('')
    try {
      const extracted = await shortlisting.parseJobDescription(role, {
        file: jdFile,
        text: criteria.jd_text,
      })
      setCriteria(criteriaForm(extracted))
      if (extracted.company_name) setCompany(extracted.company_name)
      if (extracted.role_title) {
        setJobTitle(extracted.role_title)
        setTitle(`${extracted.company_name ? `${extracted.company_name} · ` : ''}${extracted.role_title}`)
      }
      const detected = [
        extracted.company_name ? `Company: ${extracted.company_name}` : 'Company not detected',
        extracted.role_title ? `Role: ${extracted.role_title}` : 'Role not detected',
        extracted.required_skills?.length ? `Skills: ${extracted.required_skills.join(', ')}` : 'Skills not detected',
      ]
      setMessage(
        `JD parsing complete; this does not create results yet. ${detected.join(' · ')}. ` +
        'Review Eligibility & skills below, fill any missing required fields, then click Run Shortlisting & Rank.',
      )
      window.setTimeout(() => eligibilityRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 0)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  async function runShortlist(event) {
    event.preventDefault()
    setBusy(true); setError(''); setMessage('')
    const numericCriteria = {
      min_tenth_percent: numericValue(criteria.min_tenth_percent),
      min_twelfth_percent: numericValue(criteria.min_twelfth_percent),
      min_diploma_percent: numericValue(criteria.min_diploma_percent),
      min_ug_cgpa: numericValue(criteria.min_ug_cgpa),
      max_active_backlogs: numericValue(criteria.max_active_backlogs),
      max_total_backlogs: numericValue(criteria.max_total_backlogs),
    }
    const payload = {
      title: title.trim(),
      company_name: company.trim(),
      role_title: jobTitle.trim(),
      source_type: candidateFile ? 'excel'
        : jdFile?.name.toLowerCase().endsWith('.eml') ? 'email'
          : jdFile?.name.toLowerCase().endsWith('.xlsx') ? 'excel'
            : jdFile ? 'pdf' : 'manual',
      criteria: {
        ...numericCriteria,
        allowed_departments: csv(criteria.allowed_departments),
        allowed_batches: csv(criteria.allowed_batches),
        required_skills: csv(criteria.required_skills),
        unplaced_only: criteria.unplaced_only,
        allowed_placed_companies: csv(criteria.allowed_placed_companies),
        jd_text: criteria.jd_text,
      },
    }
    Object.keys(payload.criteria).forEach(key => {
      if (payload.criteria[key] === undefined || payload.criteria[key] === '') delete payload.criteria[key]
    })
    try {
      const result = await shortlisting.runShortlisting(role, payload, candidateFile)
      setActiveRun(result)
      setRuns(current => [result, ...current.filter(run => run.id !== result.id)])
      setMessage(`Shortlisting complete: ${result.eligible_count} eligible from ${result.total_evaluated} evaluated.`)
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setBusy(false)
    }
  }

  async function changeDecision(studentId, decision) {
    if (!activeRun) return
    setError('')
    try {
      const updated = await shortlisting.updateShortlistDecision(role, activeRun.id, studentId, decision)
      const patch = run => run.id !== activeRun.id ? run : {
        ...run,
        shortlisted_count: run.results.filter(item => item.student_id === studentId
          ? updated.decision === 'shortlisted'
          : item.decision === 'shortlisted').length,
        results: run.results.map(item => item.student_id === studentId ? { ...item, ...updated } : item),
      }
      setActiveRun(patch)
      setRuns(current => current.map(patch))
    } catch (requestError) {
      setError(requestError.message)
    }
  }

  async function exportRun() {
    if (!activeRun) return
    setBusy(true); setError('')
    try { await shortlisting.downloadShortlist(role, activeRun.id) }
    catch (requestError) { setError(requestError.message) }
    finally { setBusy(false) }
  }

  return <>
    <PageHeader
      title={role === 'administrator' ? 'Candidate review' : 'Shortlist review'}
      description="Apply deterministic eligibility filters, then rank eligible students against the role requirements."
      action={<button className="academic-refresh" onClick={loadRuns}><RefreshCw size={14} /> Refresh</button>}
    />
    <Notice error={Boolean(error)}>{error}</Notice>
    <Notice>{message}</Notice>

    <div className="shortlist-workspace">
      <section className="panel shortlist-setup">
        <div className="panel-heading"><div><h2>Job description</h2><p>Upload an .eml, .pdf, or .xlsx file, or paste the description below.</p></div></div>
        <form className="academic-form" onSubmit={parseCriteria}>
          <label>Company JD file<input type="file" accept=".eml,.pdf,.xlsx" onChange={event => setJdFile(event.target.files?.[0] || null)} /></label>
          {jdFile && <div className="shortlist-file"><FileSpreadsheet size={14} />{jdFile.name}<button type="button" onClick={() => setJdFile(null)}>Remove</button></div>}
          <label>Or paste job description<textarea value={criteria.jd_text} onChange={event => setField('jd_text', event.target.value)} rows="5" placeholder="Role, required skills, academic cutoffs, allowed departments and batches…" /></label>
          <button className="desktop-primary" disabled={busy || (!jdFile && !criteria.jd_text.trim())}><Sparkles size={14} />{busy ? 'Parsing…' : 'Parse Criteria'}</button>
        </form>

        <div className="shortlist-divider" />
        <div className="panel-heading shortlist-criteria-heading" ref={eligibilityRef}><div><h2>Eligibility & skills</h2><p>Review parsed requirements; all fields remain editable. Name, company, and role are required to run.</p></div></div>
        <form className="academic-form" onSubmit={runShortlist}>
          <div className="shortlist-form-grid">
            <CriteriaText label="Shortlist name" value={title} onChange={value => setTitle(value)} placeholder="e.g. Summer Software Engineer" />
            <CriteriaText label="Company" value={company} onChange={value => setCompany(value)} placeholder="Company name" />
            <CriteriaText label="Role title" value={jobTitle} onChange={value => setJobTitle(value)} placeholder="Role title" />
            <CriteriaText label="Minimum 10th %" value={criteria.min_tenth_percent} onChange={value => setField('min_tenth_percent', value)} placeholder="e.g. 60" />
            <CriteriaText label="Minimum 12th / Diploma %" value={criteria.min_twelfth_percent} onChange={value => setField('min_twelfth_percent', value)} placeholder="e.g. 60" />
            <CriteriaText label="Minimum Diploma %" value={criteria.min_diploma_percent} onChange={value => setField('min_diploma_percent', value)} placeholder="Optional cutoff" />
            <CriteriaText label="Minimum UG CGPA" value={criteria.min_ug_cgpa} onChange={value => setField('min_ug_cgpa', value)} placeholder="e.g. 7.0" />
            <CriteriaText label="Maximum standing arrears" value={criteria.max_active_backlogs} onChange={value => setField('max_active_backlogs', value)} placeholder="e.g. 0" />
            <CriteriaText label="Maximum total arrears" value={criteria.max_total_backlogs} onChange={value => setField('max_total_backlogs', value)} placeholder="e.g. 0" />
            <CriteriaText label="Allowed departments (comma-separated)" value={criteria.allowed_departments} onChange={value => setField('allowed_departments', value)} placeholder="CSE, ECE" />
            <CriteriaText label="Allowed batches (comma-separated)" value={criteria.allowed_batches} onChange={value => setField('allowed_batches', value)} placeholder="2024-2028, 2025-2029" />
            <CriteriaText label="Required skills (comma-separated)" value={criteria.required_skills} onChange={value => setField('required_skills', value)} placeholder="Python, SQL, React" />
            <CriteriaText label="Placed-company exceptions" value={criteria.allowed_placed_companies} onChange={value => setField('allowed_placed_companies', value)} placeholder="Company exceptions, if any" />
          </div>
          <label className="shortlist-check"><input type="checkbox" checked={criteria.unplaced_only} onChange={event => setField('unplaced_only', event.target.checked)} /> Unplaced students only (except listed companies)</label>
          <label>Optional candidate Student Database (.xlsx)<input type="file" accept=".xlsx" onChange={event => setCandidateFile(event.target.files?.[0] || null)} /></label>
          {candidateFile && <div className="shortlist-file"><FileSpreadsheet size={14} />{candidateFile.name}<button type="button" onClick={() => setCandidateFile(null)}>Remove</button></div>}
          {(!title.trim() || !company.trim() || !jobTitle.trim()) && <div className="shortlist-run-help">Enter a shortlist name, company, and role title to enable the run button.</div>}
          <button className="desktop-primary" disabled={busy || !title.trim() || !company.trim() || !jobTitle.trim()}><Search size={14} />{busy ? 'Running…' : 'Run Shortlisting & Rank'}</button>
        </form>
      </section>

      <section className="panel shortlist-results">
        <div className="panel-heading shortlist-results-heading">
          <div><h2>Student Database results</h2><p>{activeRun ? `${activeRun.title} · ${activeRun.eligible_count} eligible / ${activeRun.total_evaluated} evaluated · ${shortDate(activeRun.created_at)}` : 'Run a shortlist to view ranked students.'}</p></div>
          <button className="academic-secondary" disabled={!activeRun || busy} onClick={exportRun}><Download size={14} /> Download Updated Excel (.xlsx)</button>
        </div>
        {runs.length > 0 && <div className="shortlist-filters">
          <label>Previous runs<select value={activeRun?.id || ''} onChange={event => setActiveRun(runs.find(run => run.id === event.target.value) || null)}>
            {runs.map(run => <option key={run.id} value={run.id}>{run.title} · {shortDate(run.created_at)}</option>)}
          </select></label>
          <label className="shortlist-search">Search students<input value={search} onChange={event => setSearch(event.target.value)} placeholder="Name, register number, skill…" /></label>
        </div>}
        {loading ? <div className="academic-empty">Loading shortlist runs…</div>
          : !activeRun ? <div className="academic-empty">No shortlist results yet. Parse a JD or enter criteria above, then run shortlisting.</div>
            : <div className="academic-table-wrap shortlist-table-wrap"><table className="academic-table shortlist-table">
              <thead><tr>
                <th>Priority</th><th>University Registration Number</th><th>Name / Email</th><th>Department</th><th>Batch</th>
                <th>10th %</th><th>12th %</th><th>Diploma %</th><th>UG CGPA</th><th>Standing Arrears</th><th>Total Arrears</th>
                <th>Phone</th><th>Placement Status</th><th>Eligibility</th><th>Match Score %</th><th>Matched Skills</th>
                <th>Missing Skills</th><th>Ineligible Reasons</th><th>Decision</th>
              </tr></thead>
              <tbody>{visibleResults.map(item => <tr key={item.student_id}>
                <td>{item.priority_rank ?? '—'}</td>
                <td>{item.register_number || '—'}</td>
                <td><b>{item.full_name || '—'}</b><small className="table-subtext">{item.email || '—'}</small></td>
                <td>{item.department_name || '—'}</td><td>{item.batch_name || '—'}</td>
                <td>{item.tenth_percent ?? '—'}</td><td>{item.twelfth_percent ?? '—'}</td><td>{item.diploma_percent ?? '—'}</td>
                <td>{item.cgpa ?? '—'}</td><td>{item.active_backlogs ?? '—'}</td><td>{item.total_backlogs ?? '—'}</td>
                <td>{item.phone || '—'}</td><td>{item.is_placed ? `Placed${item.placed_company ? ` · ${item.placed_company}` : ''}` : 'Unplaced'}</td>
                <td><span className={`academic-status ${item.eligible ? 'active' : 'inactive'}`}>{item.eligible ? 'Eligible' : 'Ineligible'}</span></td>
                <td>{item.match_score == null ? '—' : `${Number(item.match_score).toFixed(2)}%`}</td>
                <td>{(item.matched_skills || []).join(', ') || '—'}</td><td>{(item.missing_skills || []).join(', ') || '—'}</td>
                <td className="shortlist-reasons">{(item.ineligible_reasons || []).join('; ') || '—'}</td>
                <td><select aria-label={`Decision for ${item.full_name || item.register_number}`} value={item.decision} onChange={event => changeDecision(item.student_id, event.target.value)}>
                  <option value="shortlisted" disabled={!item.eligible}>Shortlisted</option>
                  <option value="waitlisted" disabled={!item.eligible}>Waitlisted</option>
                  <option value="rejected">Rejected</option>
                </select></td>
              </tr>)}</tbody>
            </table></div>}
        {activeRun && <footer>Decisions are editable for human review; eligibility and ranking remain advisory and auditable.</footer>}
      </section>
    </div>
  </>
}
