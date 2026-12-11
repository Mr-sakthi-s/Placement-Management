import { useEffect, useState } from 'react'
import { Activity, ArrowUpRight, Building2, CalendarDays, ClipboardCheck, FileSpreadsheet, UserRoundCheck, Users } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useAuth } from '../services/AuthContext.jsx'
import * as academic from '../services/academicApi.js'

const adminTasks=[['Academic batches','Manage year groups and their student associations','/batches',CalendarDays],['Departments','Manage departments and coordinator assignments','/departments',Building2],['Student academics','Assign students to a department and batch','/students',Users]]
const coordinatorTasks=[['Department students','View student records in your assigned departments','/students',Users],['Assigned drives','Drive assignment API pending','/drives',CalendarDays],['Department candidate selection','Candidate API pending','/selection',ClipboardCheck]]

export default function Dashboard(){
 const {user}=useAuth(),coordinator=user?.role==='coordinator'
 const [academicData,setAcademicData]=useState({departments:[],batches:[],students:[]})
 const [loading,setLoading]=useState(true),[loadError,setLoadError]=useState('')
 useEffect(()=>{
  let mounted=true
  const request=coordinator
   ?Promise.all([academic.listMyDepartments(),academic.listMyStudents()]).then(([departments,students])=>({departments,batches:[],students}))
   :Promise.all([academic.listDepartments(),academic.listBatches(),academic.listStudents()]).then(([departments,batches,students])=>({departments,batches,students}))
  request.then(data=>{if(mounted){setAcademicData(data);setLoadError('')}}).catch(error=>{if(mounted)setLoadError(error.message)}).finally(()=>{if(mounted)setLoading(false)})
  return ()=>{mounted=false}
 },[coordinator])
 const tasks=coordinator?coordinatorTasks:adminTasks
 const activeStudents=academicData.students.filter(student=>student.status==='active').length
 const metrics=coordinator?[
  ['Department students',Users,loading?'…':activeStudents, 'Active records in assigned departments'],
  ['Assigned departments',Building2,loading?'…':academicData.departments.length,'Departments assigned to your account'],
  ['Profile verification',UserRoundCheck,'—','Verification API pending'],
  ['Assigned drives',CalendarDays,'—','Drive assignment API pending'],
 ]:[
  ['Active students',Users,loading?'…':activeStudents,'Associated with an active academic record'],
  ['Departments',Building2,loading?'…':academicData.departments.length,'Institution departments'],
  ['Active batches',CalendarDays,loading?'…':academicData.batches.filter(batch=>batch.status==='active').length,'Academic year groups'],
  ['Pending actions',ClipboardCheck,'—','Workflow APIs pending'],
 ]
 const departmentScope=coordinator
  ?academicData.departments.map(department=>`${department.name} (${department.code})`).join(', ')||'No department assigned'
  :'All institution departments'
 return <><header className="topbar"><div><div className="eyebrow">{coordinator?'DEPARTMENT COORDINATION':'PLACEMENT CELL'} / OVERVIEW</div><h1>Welcome, {user?.full_name}</h1><p>{coordinator?'Review the records in your assigned departments.':'Manage academic setup and placement operations.'}</p></div><span className="module-status">{coordinator?'Coordinator':'Administrator'} account</span></header>
  <section className="dashboard-notice"><Activity size={17}/><span><b>Academic management is connected.</b> Drive, verification and candidate workflow data will appear when those modules are implemented.</span></section>
  {loadError&&<section className="academic-notice is-error" role="alert">Could not load academic summary: {loadError}</section>}
  <div className="stats">{metrics.map(([title,Icon,value,note])=><article className="stat-card" key={title}><div className="stat-header"><span>{title}</span><span className="stat-icon"><Icon size={16}/></span></div><div className="stat-number">{value}</div><div className="stat-note">{note}</div></article>)}</div>
  <div className="content-grid"><section className="panel"><div className="panel-heading"><div><h2>{coordinator?'Coordinator workspace':'Academic setup'}</h2><p>Shortcuts available for your role</p></div></div>{tasks.map(([title,detail,path,Icon])=><Link to={path} className="task-row task-link" key={title}><span className="task-icon"><Icon size={16}/></span><div><b>{title}</b><small>{detail}</small></div><ArrowUpRight size={15}/></Link>)}</section>
   <section className="panel"><div className="panel-heading"><div><h2>Access and scope</h2><p>Role and department access</p></div></div><div className="scope-row"><span>Signed in as</span><b>{user?.email}</b></div><div className="scope-row"><span>Role</span><b>{coordinator?'Department Coordinator':'Placement Administrator'}</b></div><div className="scope-row"><span>Department scope</span><b>{loading?'Loading…':departmentScope}</b></div><div className="scope-explanation">{coordinator?'The API limits student records to departments assigned to your coordinator account.':'Administrator access covers institution academic batches, departments and student academic associations.'}</div></section></div><footer>Placement Coordination System <span>•</span> Development workspace</footer></>
}
