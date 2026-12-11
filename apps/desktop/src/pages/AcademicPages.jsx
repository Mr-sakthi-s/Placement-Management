import { useCallback, useEffect, useState } from 'react'
import { Archive, Check, Edit3, Plus, RefreshCw, Users, X } from 'lucide-react'
import { useAuth } from '../services/AuthContext.jsx'
import * as academic from '../services/academicApi.js'

function PageHeader({eyebrow, title, description, action}) {
  return <header className="topbar academic-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>{action}</header>
}
function Notice({children, error = false}) { return children ? <div className={`academic-notice${error ? ' is-error' : ''}`} role={error ? 'alert' : 'status'}>{children}</div> : null }
function Empty({children}) { return <div className="academic-empty">{children}</div> }
function Status({value, active}) { return <span className={`academic-status ${active ? 'active' : value === 'archived' ? 'archived' : 'inactive'}`}>{value}</span> }
function useLoader(load) {
  const [refreshKey, setRefreshKey] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const reload = useCallback(() => setRefreshKey(value => value + 1), [])
  useEffect(() => {
    let mounted = true
    setLoading(true)
    load().then(() => { if (mounted) setError('') }).catch(e => { if (mounted) setError(e.message) }).finally(() => { if (mounted) setLoading(false) })
    return () => { mounted = false }
  }, [load, refreshKey])
  return {loading, error, reload, setError}
}

export function BatchManagementPage() {
  const [batches, setBatches] = useState([])
  const [form, setForm] = useState({name:'', start_year:'', end_year:''})
  const [editing, setEditing] = useState(null)
  const [busy, setBusy] = useState(false)
  const load = useCallback(async () => setBatches(await academic.listBatches()), [])
  const {loading, error, reload, setError} = useLoader(load)
  function resetForm() { setForm({name:'', start_year:'', end_year:''}); setEditing(null) }
  function beginEdit(batch) { setEditing(batch.id); setForm({name:batch.name, start_year:String(batch.start_year), end_year:String(batch.end_year)}) }
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('')
    const payload = {name:form.name, start_year:Number(form.start_year), end_year:Number(form.end_year)}
    try { if (editing) await academic.updateBatch(editing, payload); else await academic.createBatch(payload); resetForm(); reload() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  async function changeStatus(batch, action) {
    if (action === 'archive' && !window.confirm(`Archive “${batch.name}”? Its student associations will be retained, and the batch cannot be reactivated.`)) return
    setError(''); try { await academic.setBatchStatus(batch.id, action); reload() } catch (e) { setError(e.message) }
  }
  return <>
    <PageHeader eyebrow="ACADEMIC SETUP" title="Academic batches" description="Manage year groups and retain their student associations." action={<button className="academic-refresh" onClick={reload} title="Refresh batches"><RefreshCw size={14}/> Refresh</button>} />
    <Notice error={Boolean(error)}>{error}</Notice>
    <div className="academic-grid">
      <section className="panel academic-form-panel"><div className="panel-heading"><div><h2>{editing ? 'Edit batch' : 'Create a batch'}</h2><p>Year range must be valid and unique.</p></div></div>
        <form className="academic-form" onSubmit={submit}>
          <label>Batch name<input value={form.name} onChange={e=>setForm({...form,name:e.target.value})} required maxLength="120" placeholder="For example, 2026–2030"/></label>
          <div className="academic-form-row"><label>Starting year<input type="number" min="1900" max="2200" value={form.start_year} onChange={e=>setForm({...form,start_year:e.target.value})} required/></label><label>Ending year<input type="number" min="1901" max="2201" value={form.end_year} onChange={e=>setForm({...form,end_year:e.target.value})} required/></label></div>
          <div className="academic-form-actions"><button className="desktop-primary" disabled={busy}>{editing ? <Check size={14}/> : <Plus size={14}/>} {busy ? 'Saving…' : editing ? 'Save changes' : 'Create batch'}</button>{editing&&<button type="button" className="academic-secondary" onClick={resetForm}>Cancel</button>}</div>
        </form>
      </section>
      <section className="panel academic-table-panel"><div className="panel-heading"><div><h2>All batches</h2><p>{batches.length} academic batch{batches.length===1?'':'es'} · counts include archived student records.</p></div></div>
        {loading?<Empty>Loading batches…</Empty>:batches.length===0?<Empty>No batches yet. Create one when your academic year details are ready.</Empty>:<div className="academic-table-wrap"><table className="academic-table"><thead><tr><th>Batch</th><th>Years</th><th>Students</th><th>Status</th><th>Actions</th></tr></thead><tbody>{batches.map(batch=><tr key={batch.id}><td><b>{batch.name}</b></td><td>{batch.start_year}–{batch.end_year}</td><td><span className="count-cell"><Users size={13}/>{batch.student_count}</span></td><td><Status value={batch.status} active={batch.status==='active'}/></td><td><div className="academic-row-actions">{batch.status!=='archived'&&<><button title="Edit batch" onClick={()=>beginEdit(batch)}><Edit3 size={14}/></button>{batch.status==='active'?<button title="Deactivate batch" onClick={()=>changeStatus(batch,'deactivate')}><X size={14}/></button>:<button title="Activate batch" onClick={()=>changeStatus(batch,'activate')}><Check size={14}/></button>}<button title="Archive batch" onClick={()=>changeStatus(batch,'archive')}><Archive size={14}/></button></>}</div></td></tr>)}</tbody></table></div>}
      </section>
    </div><footer>Archived batches remain available for historical records and cannot receive new students.</footer>
  </>
}

export function DepartmentManagementPage() {
  const [departments, setDepartments] = useState([]), [accounts, setAccounts] = useState([])
  const [selected, setSelected] = useState(null), [assignments, setAssignments] = useState([])
  const [coordinatorId, setCoordinatorId] = useState(''), [form, setForm] = useState({name:'',code:''}), [editing,setEditing]=useState(null)
  const [busy,setBusy]=useState(false)
  const load = useCallback(async()=>{const [deps,users]=await Promise.all([academic.listDepartments(),academic.listCoordinatorAccounts()]);setDepartments(deps);setAccounts(users);if(selected&&!deps.some(dep=>dep.id===selected))setSelected(null)},[selected])
  const {loading,error,reload,setError}=useLoader(load)
  const loadAssignments=useCallback(async()=>{if(selected)setAssignments(await academic.listDepartmentCoordinators(selected));else setAssignments([])},[selected])
  const assignmentsState=useLoader(loadAssignments)
  function resetForm(){setForm({name:'',code:''});setEditing(null)}
  async function submit(event){event.preventDefault();setBusy(true);setError('');try{if(editing)await academic.updateDepartment(editing,form);else await academic.createDepartment(form);resetForm();reload()}catch(e){setError(e.message)}finally{setBusy(false)}}
  function beginEdit(dep){setEditing(dep.id);setForm({name:dep.name,code:dep.code})}
  async function toggle(dep,action){setError('');try{await academic.setDepartmentStatus(dep.id,action);reload()}catch(e){setError(e.message)}}
  async function assign(event){event.preventDefault();if(!selected||!coordinatorId)return;setBusy(true);setError('');try{await academic.assignCoordinator(selected,coordinatorId);setCoordinatorId('');reloadAssignments()}catch(e){setError(e.message)}finally{setBusy(false)}}
  const reloadAssignments=assignmentsState.reload
  async function deactivate(id){setError('');try{await academic.deactivateCoordinatorAssignment(selected,id);reloadAssignments()}catch(e){setError(e.message)}}
  return <>
    <PageHeader eyebrow="ACADEMIC SETUP" title="Departments" description="Manage institutional departments and assign coordinator access." action={<button className="academic-refresh" onClick={reload}><RefreshCw size={14}/> Refresh</button>} />
    <Notice error={Boolean(error||assignmentsState.error)}>{error||assignmentsState.error}</Notice>
    <div className="academic-grid">
      <section className="panel academic-form-panel"><div className="panel-heading"><div><h2>{editing?'Edit department':'Add a department'}</h2><p>Department names and codes must be unique.</p></div></div><form className="academic-form" onSubmit={submit}><label>Department name<input value={form.name} onChange={e=>setForm({...form,name:e.target.value})} required maxLength="120" placeholder="Department name"/></label><label>Department code<input value={form.code} onChange={e=>setForm({...form,code:e.target.value.toUpperCase()})} required maxLength="32" placeholder="Example: CSE"/></label><div className="academic-form-actions"><button className="desktop-primary" disabled={busy}>{editing?<Check size={14}/>:<Plus size={14}/>} {busy?'Saving…':editing?'Save changes':'Add department'}</button>{editing&&<button type="button" className="academic-secondary" onClick={resetForm}>Cancel</button>}</div></form></section>
      <section className="panel academic-table-panel"><div className="panel-heading"><div><h2>Departments</h2><p>Student counts include all retained student records.</p></div></div>{loading?<Empty>Loading departments…</Empty>:departments.length===0?<Empty>No departments have been created yet.</Empty>:<div className="academic-table-wrap"><table className="academic-table"><thead><tr><th>Department</th><th>Code</th><th>Students</th><th>Status</th><th>Actions</th></tr></thead><tbody>{departments.map(dep=><tr key={dep.id} className={selected===dep.id?'selected-row':''}><td><button className="academic-link-button" onClick={()=>setSelected(dep.id)}>{dep.name}</button></td><td>{dep.code}</td><td><span className="count-cell"><Users size={13}/>{dep.student_count}</span></td><td><Status value={dep.is_active?'active':'inactive'} active={dep.is_active}/></td><td><div className="academic-row-actions"><button title="Edit department" onClick={()=>beginEdit(dep)}><Edit3 size={14}/></button><button title={dep.is_active?'Deactivate department':'Activate department'} onClick={()=>toggle(dep,dep.is_active?'deactivate':'activate')}>{dep.is_active?<X size={14}/>:<Check size={14}/>}</button></div></td></tr>)}</tbody></table></div>}</section>
    </div>
    <section className="panel academic-coordinator-panel"><div className="panel-heading"><div><h2>Coordinator assignments</h2><p>{selected?`Department: ${departments.find(dep=>dep.id===selected)?.name||''}`:'Select a department above to manage its coordinators.'}</p></div></div>{selected&&<><form className="academic-inline-form" onSubmit={assign}><label htmlFor="coordinator-select">Coordinator account</label><select id="coordinator-select" value={coordinatorId} onChange={e=>setCoordinatorId(e.target.value)} required><option value="">Choose a coordinator</option>{accounts.map(account=><option key={account.id} value={account.id}>{account.full_name} · {account.email}</option>)}</select><button className="academic-secondary" disabled={busy||!coordinatorId}><Plus size={14}/> Assign</button></form>{assignmentsState.loading?<Empty>Loading assignments…</Empty>:assignments.length===0?<Empty>No coordinator assigned to this department.</Empty>:<div className="academic-assignment-list">{assignments.map(item=><div className="academic-assignment" key={item.coordinator_id}><span><b>{item.full_name}</b><small>{item.email}</small></span><Status value={item.is_active?'active':'inactive'} active={item.is_active}/>{item.is_active&&<button className="academic-secondary" onClick={()=>deactivate(item.coordinator_id)}>Remove assignment</button>}</div>)}</div>}</>}</section>
    <footer>Department records are deactivated rather than deleted, preserving linked student history.</footer>
  </>
}

export function StudentManagementPage() {
  const {user}=useAuth()
  return user?.role==='coordinator'?<CoordinatorStudents/>:<AdministratorStudents/>
}

function AdministratorStudents(){
  const [students,setStudents]=useState([]),[accounts,setAccounts]=useState([]),[departments,setDepartments]=useState([]),[batches,setBatches]=useState([])
  const [form,setForm]=useState({user_id:'',department_id:'',academic_batch_id:''}),[editing,setEditing]=useState(null),[editForm,setEditForm]=useState({department_id:'',academic_batch_id:''}),[busy,setBusy]=useState(false)
  const load=useCallback(async()=>{const [rows,unassigned,deps,years]=await Promise.all([academic.listStudents(),academic.listUnassignedStudentAccounts(),academic.listDepartments(true),academic.listBatches()]);setStudents(rows);setAccounts(unassigned);setDepartments(deps);setBatches(years.filter(batch=>batch.status==='active'))},[])
  const {loading,error,reload,setError}=useLoader(load)
  async function submit(event){event.preventDefault();setBusy(true);setError('');try{await academic.assignStudent(form);setForm({user_id:'',department_id:'',academic_batch_id:''});reload()}catch(e){setError(e.message)}finally{setBusy(false)}}
  async function saveEdit(id){setBusy(true);setError('');try{await academic.updateStudentAssociation(id,editForm);setEditing(null);reload()}catch(e){setError(e.message)}finally{setBusy(false)}}
  async function status(id,next){if(next==='archived'&&!window.confirm('Archive this student record? It will remain in history and cannot be reactivated.'))return;setError('');try{await academic.setStudentStatus(id,next);reload()}catch(e){setError(e.message)}}
  return <>
    <PageHeader eyebrow="STUDENT ACADEMICS" title="Students" description="Associate existing student accounts with one active batch and department." action={<button className="academic-refresh" onClick={reload}><RefreshCw size={14}/> Refresh</button>} />
    <Notice error={Boolean(error)}>{error}</Notice>
    <section className="panel academic-form-panel student-association-panel"><div className="panel-heading"><div><h2>Assign an existing student account</h2><p>Accounts are linked to a single academic record; no duplicate user account is created.</p></div></div>{accounts.length===0?<Empty>There are no unassigned active student accounts.</Empty>:<form className="academic-form student-association-form" onSubmit={submit}><label>Student account<select required value={form.user_id} onChange={e=>setForm({...form,user_id:e.target.value})}><option value="">Choose an unassigned student</option>{accounts.map(a=><option key={a.id} value={a.id}>{a.full_name} · {a.email}</option>)}</select></label><label>Department<select required value={form.department_id} onChange={e=>setForm({...form,department_id:e.target.value})}><option value="">Choose a department</option>{departments.map(d=><option key={d.id} value={d.id}>{d.name} ({d.code})</option>)}</select></label><label>Academic batch<select required value={form.academic_batch_id} onChange={e=>setForm({...form,academic_batch_id:e.target.value})}><option value="">Choose a batch</option>{batches.map(b=><option key={b.id} value={b.id}>{b.name} · {b.start_year}–{b.end_year}</option>)}</select></label><button className="desktop-primary" disabled={busy||!accounts.length}><Plus size={14}/> {busy?'Saving…':'Assign student'}</button></form>}</section>
    <section className="panel academic-table-panel student-list-panel"><div className="panel-heading"><div><h2>Student academic records</h2><p>Batch and department references are required and validated by the API.</p></div></div>{loading?<Empty>Loading students…</Empty>:students.length===0?<Empty>No student academic records yet.</Empty>:<div className="academic-table-wrap"><table className="academic-table"><thead><tr><th>Student</th><th>Department</th><th>Batch</th><th>Status</th><th>Actions</th></tr></thead><tbody>{students.map(student=><tr key={student.id}><td><b>{student.full_name}</b><small className="table-subtext">{student.email}</small></td><td>{editing===student.id?<select value={editForm.department_id} onChange={e=>setEditForm({...editForm,department_id:e.target.value})}>{departments.map(dep=><option key={dep.id} value={dep.id}>{dep.name}</option>)}</select>:<>{student.department_name} <small>({student.department_code})</small></>}</td><td>{editing===student.id?<select value={editForm.academic_batch_id} onChange={e=>setEditForm({...editForm,academic_batch_id:e.target.value})}>{batches.map(batch=><option key={batch.id} value={batch.id}>{batch.name}</option>)}</select>:student.batch_name}</td><td><Status value={student.status} active={student.status==='active'}/></td><td><div className="academic-row-actions">{student.status!=='archived'&&<>{editing===student.id?<><button title="Save association" onClick={()=>saveEdit(student.id)}><Check size={14}/></button><button title="Cancel edit" onClick={()=>setEditing(null)}><X size={14}/></button></>:<button title="Edit association" onClick={()=>{setEditing(student.id);setEditForm({department_id:student.department_id,academic_batch_id:student.academic_batch_id})}}><Edit3 size={14}/></button>}{student.status==='active'?<button title="Deactivate student" onClick={()=>status(student.id,'inactive')}><X size={14}/></button>:<button title="Reactivate student" onClick={()=>status(student.id,'active')}><Check size={14}/></button>}<button title="Archive student" onClick={()=>status(student.id,'archived')}><Archive size={14}/></button></>}</div></td></tr>)}</tbody></table></div>}</section>
  </>
}

function CoordinatorStudents(){
  const [departments,setDepartments]=useState([]),[students,setStudents]=useState([]),[selected,setSelected]=useState('')
  const loadDepartments=useCallback(async()=>{const result=await academic.listMyDepartments();setDepartments(result);if(!selected&&result.length)setSelected(result[0].id);else if(selected&&!result.some(dep=>dep.id===selected))setSelected(result[0]?.id||'')},[selected])
  const departmentsState=useLoader(loadDepartments)
  const loadStudents=useCallback(async()=>{if(!selected){setStudents([]);return}setStudents(await academic.listMyStudents(selected))},[selected])
  const studentsState=useLoader(loadStudents)
  return <>
    <PageHeader eyebrow="COORDINATOR WORKSPACE" title="Department students" description="Student records are limited to departments assigned to your account." action={<button className="academic-refresh" onClick={()=>{departmentsState.reload();studentsState.reload()}}><RefreshCw size={14}/> Refresh</button>} />
    <Notice error={Boolean(departmentsState.error||studentsState.error)}>{departmentsState.error||studentsState.error}</Notice>
    {departments.length>1&&<section className="panel coordinator-department-select"><label htmlFor="department-filter">Assigned department</label><select id="department-filter" value={selected} onChange={e=>setSelected(e.target.value)}>{departments.map(dep=><option key={dep.id} value={dep.id}>{dep.name} ({dep.code})</option>)}</select></section>}
    <section className="panel academic-table-panel student-list-panel"><div className="panel-heading"><div><h2>{departments.find(dep=>dep.id===selected)?.name||'Assigned students'}</h2><p>{students.length} associated student record{students.length===1?'':'s'} · read-only academic associations.</p></div></div>{departmentsState.loading||studentsState.loading?<Empty>Loading department records…</Empty>:departments.length===0?<Empty>No department is assigned to this coordinator account. Ask an administrator to assign your department.</Empty>:students.length===0?<Empty>No students are associated with this department yet.</Empty>:<div className="academic-table-wrap"><table className="academic-table"><thead><tr><th>Student</th><th>Batch</th><th>Department</th><th>Status</th></tr></thead><tbody>{students.map(student=><tr key={student.id}><td><b>{student.full_name}</b><small className="table-subtext">{student.email}</small></td><td>{student.batch_name}</td><td>{student.department_name} ({student.department_code})</td><td><Status value={student.status} active={student.status==='active'}/></td></tr>)}</tbody></table></div>}</section>
  </>
}
