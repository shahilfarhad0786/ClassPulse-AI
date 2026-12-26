import {useState} from 'react'
import {Icon} from './Shell.jsx'
const zone={timeZone:'Asia/Kolkata'}
const stamp=(value,options={dateStyle:'medium',timeStyle:'short'})=>value?new Date(value).toLocaleString('en-IN',{...zone,...options}):'—'
const day=v=>new Date(v).toLocaleDateString('sv-SE',zone)
const clock=v=>stamp(v,{hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false})
const saved=r=>stamp(r.saved_at.replace(' ','T')+'Z')
function Cards({values}){return <div className="cardsCP">{values.map(([k,n,icon])=><div key={k}><span><Icon name={icon}/></span><div><small>{k}</small><strong>{n}</strong></div></div>)}</div>}
export function Model(){return <p>Private evaluation charts are excluded from this source edition.</p>}
function Schedule({slots,open}){
 const dates=[...new Set(slots.map(s=>day(s.start)))].sort()
 const [picked,choose]=useState('')
 const [today]=useState(()=>day(Date.now()))
 const selected=dates.includes(picked)?picked:dates.find(d=>d>=today)||dates.at(-1)
 return <section className="panelCP"><div className="rowCP"><h2>Class schedule</h2>
 {dates.length>0&&<select aria-label="Schedule date" value={selected} onChange={e=>choose(e.target.value)}>{dates.map(d=><option key={d} value={d}>{stamp(d+'T12:00:00+05:30',{dateStyle:'medium'})}</option>)}</select>}</div>
 {slots.length?<div className="tableCP"><table><thead><tr><th>Time · IST</th><th>Room</th><th>Period</th><th>Assigned teacher</th></tr></thead><tbody>
 {slots.filter(s=>day(s.start)===selected).map((s,i)=><tr key={i}><td>{clock(s.start)} – {clock(s.end)}</td><td>{s.room}</td><td><span className="tagCP">{s.period}</span></td><td>{s.assigned_teacher}</td></tr>)}</tbody></table></div>:<p>No classes scheduled for this selection.</p>}
 <button className="linkCP" onClick={()=>open('Timetable')}>Manage timetable <Icon name="arrow"/></button></section>
}
export function Overview({rows,slots,open,loading,historyError,scheduleError}){
 const [room,pick]=useState('')
 const rooms=[...new Set([...slots,...rows].map(s=>s.room))].sort()
 const active=rooms.includes(room)?room:''
 const match=r=>!active||r.room===active
 const reports=rows.filter(match),schedule=slots.filter(match),busy=loading||historyError
 return <><div className="rowCP scopeCP"><span>All dates</span><select value={active} aria-label="Filter by room" onChange={e=>pick(e.target.value)}><option value="">All rooms</option>{rooms.map(r=><option key={r}>{r}</option>)}</select></div>
 <Cards values={[[active?'Selected room':'Total rooms',busy||scheduleError?'—':active?1:rooms.length,'Rooms'],['Scheduled periods',scheduleError?'—':schedule.length,'Timetable'],['Saved reports',busy?'—':reports.length,'Reports'],['Reported events',busy?'—':reports.reduce((sum,r)=>sum+(r.assessment.events?.length||0),0),'bell']]}/>

 <div className="pairCP lowerCP">{!scheduleError&&<Schedule slots={schedule} open={open}/>}
 <section className="panelCP"><h2>Recent reports</h2><small>Footage coverage by recording</small>
 {!reports.length?<div className="blankCP"><Icon name="Recordings"/><p>{historyError|| (loading?'Loading reports…':'No saved reports yet for this selection.')}</p><button onClick={()=>open('Recordings')}>Analyze recording</button></div>:<>
 {reports.slice(0,4).map(r=>{const percent=r.assessment.presence_summary?.coverage_percent;return <div className="lineCP" key={r.video_id}><b>{r.room} · {r.assessment.period||'Unmatched'}</b><small>{r.assessment.status} · {percent==null?'Coverage unavailable':percent.toFixed(1)+'% coverage'}</small>{percent!=null&&<progress max="100" value={percent}/>}</div>})}
 <button className="linkCP" onClick={()=>open('Reports')}>All reports <Icon name="arrow"/></button></>}</section></div></>
}
function exportRows(rows){
 const quote=v=>{const s=String(v??'');return '"'+(/^\s*[=+@-]/.test(s)?"'":"")+s.replaceAll('"','""')+'"'}
 const lines=[['Room','Period','Saved IST','Class start','Class end','Coverage %','Presence %','Events'],...rows.map(r=>{const a=r.assessment;return [r.room,a.period,saved(r),a.status,a.end_assessment?.status,a.presence_summary?.coverage_percent,a.presence_summary?.class_presence_percent,a.events?.length||0]})]
 const url=URL.createObjectURL(new Blob(['\uFEFF'+lines.map(line=>line.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}))
 const a=document.createElement('a');a.href=url;a.download='ClassPulse-reports.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)
}
export function ReportList({rows,admin=false}){
 const [search,setSearch]=useState('')
 const filtered=rows.filter(r=>[r.room,r.assessment.period,r.assessment.status,r.assessment.end_assessment?.status].join(' ').toLowerCase().includes(search.trim().toLowerCase()))
 return <section className="archiveCP"><div className="rowCP"><input aria-label="Search reports" type="search" placeholder="Room, period or status" value={search} onChange={e=>setSearch(e.target.value)}/>
 {admin&&<button disabled={!filtered.length} onClick={()=>exportRows(filtered)}><Icon name="download"/> Export CSV</button>}</div>
 {!filtered.length&&<p>{rows.length?'No matching reports.':'Completed recording analyses will appear here.'}</p>}
 {filtered.map(r=><details key={r.video_id}><summary>{r.room} · {r.assessment.period??'Unmatched period'} · {r.assessment.status}</summary>
 {admin&&r.assessment.classroom_run&&<a href={'?recording='+r.assessment.recording_id+'&run='+r.assessment.classroom_run}>Open report</a>}
 <p>Saved {saved(r)} IST · Class end · {r.assessment.end_assessment?.status??'Unavailable'}</p>
 {r.assessment.presence_summary&&<p>Footage coverage {r.assessment.presence_summary.coverage_percent}% · Full-class presence {r.assessment.presence_summary.class_presence_percent==null?'unavailable':r.assessment.presence_summary.class_presence_percent+'%'}</p>}
 {(r.assessment.events??[]).map((e,i)=><article className="lineCP" key={i}><h3>{e.report}</h3><p>{e.status} · {e.teacher} · {stamp(e.actual??e.confirmed_at)}</p>
 {e.return_time&&<p>Returned {stamp(e.return_time)}</p>}
 {admin&&r.assessment.classroom_run&&(e.evidence||[]).map(n=><a key={n} href={'/classroom/'+r.assessment.classroom_run+'/evidence/'+n} target="_blank" rel="noreferrer">Evidence {n} </a>)}
 {admin&&!r.assessment.classroom_run&&(e.evidence_seconds||[]).map((t,j)=><a key={j} href={'/videos/'+r.video_id+'/evidence?seconds='+t} target="_blank" rel="noreferrer">Frame {t.toFixed(1)} s　</a>)}</article>)}</details>)}</section>
}
