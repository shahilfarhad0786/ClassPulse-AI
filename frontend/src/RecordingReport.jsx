import AddPeriod from './AddPeriod.jsx'
import {summaryWorkbook} from './summary-workbook.mjs'
import {useState,useEffect} from 'react'
import {readReport} from './recording-report.mjs'
import './recording-report.css'

const zone='Asia/Kolkata'
const time=new Intl.DateTimeFormat('en-US',{timeZone:zone,hour:'numeric',minute:'2-digit',second:'2-digit',hour12:true})
const day=new Intl.DateTimeFormat('en-GB',{timeZone:zone,day:'numeric',month:'short',year:'numeric'})
const dur=seconds=>{
 const n=Math.max(0,Math.round(seconds)),h=Math.floor(n/3600),m=Math.floor(n/60)%60,s=n%60
 return [h&&h+'h',m&&m+'m',(s||!h&&!m)?s+'s':null].filter(Boolean).join(' ')
}
function Fact({label,value,hint}){
 return <div><dt>{label}</dt><dd>{value}</dd>{hint&&<dd className="cr-hint">{hint}</dd>}</div>
}
function metrics(b,scheduled){
 const saved=b.saved?.presence_summary
 const complete=saved?saved.class_presence_percent!=null:b.missing<.0001
 const pct=saved?saved.class_presence_percent:(complete&&b.length?b.detected/b.length*100:null)
 const seen=saved?.detected_seconds??(saved?saved.detected_minutes*60:b.detected)
 const missing=saved?.missing_seconds??(saved?.missing_minutes!=null?saved.missing_minutes*60:b.missing)
 const basis=scheduled?'the scheduled class':'the recording'
 const w=v=>Math.min(100,Math.max(0,100*v/(b.length||1)))+'%'
 const canRate=scheduled&&complete&&pct!=null
 const target=canRate?((saved?.meets_75??(pct>=75))?'Met':'Below target'):'Cannot assess with incomplete footage'
 return {seen,missing,pct,basis,w,target,canRate}
}
function Presence({block:b,role,scheduled=false}){
 const {seen,missing,pct,basis,w,target}=metrics(b,scheduled)
 return <div className="cr-presence">
   <div className="cr-rate"><span>Estimated {role} presence</span>
    <strong>{pct==null?'Incomplete':pct.toFixed(2)+'%'}</strong>
    <span>{dur(seen)} of {dur(b.length)} in {basis}</span></div>
   <div className="cr-breakdown">
    <div className="cr-meter" aria-hidden="true"><i style={{width:w(seen)}}/><i style={{width:w(b.length-seen-missing)}}/><i style={{width:w(missing)}}/></div>
    <div className="cr-legend">{[['Detected',seen],['Not detected',Math.max(0,b.length-seen-missing)],['Missing data',missing]].map(([k,v])=><span key={k}><i/>{k} <b>{dur(v)}</b></span>)}</div>
    {scheduled&&<div className="cr-target">75% target &middot; {target}</div>}
   </div>
 </div>
}
function timing(b){
 const s=b.saved
 const start=s?.status
 const end=s?.end_assessment?.status
 const first=b.first==null?Infinity:b.first-b.from
 const arrival=start==='Started on time'?'On time':start==='Late start'?'Late start':start==='Not attended'?'No detection in the first 15 minutes':
   s||b.missing>.0001?'Insufficient data':first<=300?'On time':first<=900?'Late start':b.length>=900?'No detection in the first 15 minutes':'No detection'
 const departure=end==='Ended early'?(s.events?.some(e=>e.report==='Early End Report'&&e.return_time)&&!s.events?.some(e=>e.report==='Early End Report'&&!e.return_time)?'Early exit with return':'Possible early exit'):end==='Ended on time'?'Seen near the end':
   s||b.missing>.0001?'Insufficient data':b.last==null?'No detection':b.to-b.last<=300?'Seen near the end':'Review the last 5 minutes'
 return {arrival,departure}
}
export function exportRows(data,report){
 const {origin,all,classes}=report
 const stamp=t=>t==null?'Not detected':day.format(origin+t*1000)+' '+time.format(origin+t*1000)
 function breakdown(b,scheduled){
   const {seen,missing,pct,target}=metrics(b,scheduled)
   return [['First detection',stamp(b.first)],['Last detection',stamp(b.last)],['Duration',dur(b.length)],['Detected',dur(seen)],['Not detected',dur(Math.max(0,b.length-seen-missing))],['Missing data',dur(missing)],['Estimated presence (%)',pct==null?'Incomplete':Number(pct.toFixed(2))],['Detected minutes',Number((seen/60).toFixed(3))],...(scheduled?[['Presence ratio',pct==null?'Incomplete':Number((pct/100).toFixed(5))],['75% target',target]]:[])]
 }
 const rows=[['ClassPulse | Presence report','All times in IST'],['Room',data.room],['Role',data.exam?'Invigilator':'Teacher'],['Samples',all.count],['Recording start',stamp(0)],[report.estimatedEnd?'Last sample':'Recording end',stamp(all.to)],...breakdown(all,false)]
 if(!classes.length)rows.push(['Class start and end',report.timetableUnavailable?'Timetable unavailable':'Unknown - no matching timetable entry'])
 for(const b of classes){
   const {arrival,departure}=timing(b)
   rows.push([],['Period',b.period],['Assigned staff',b.assigned_teacher],['Scheduled start',stamp(b.from)],['Scheduled end',stamp(b.to)],['Start assessment',arrival],['End assessment',departure],...breakdown(b,true))
 }
 rows.push([],['Review required','A missed detection does not prove absence.'])
 return rows
}
function download(data,report,run){
 const link=document.createElement('a')
 link.href=URL.createObjectURL(summaryWorkbook(exportRows(data,report)))
 link.download='ClassPulse-Summary-'+run.slice(0,8)+'.xlsx'
 link.click()
 setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}
export function ReportBody({data,report,run,onSaved}){
 const {origin,all,classes,sampled}=report
 const role=data.exam?'invigilator':'teacher'
 const when=sec=>{
   if(sec==null)return 'Not detected'
   const ms=origin+Math.round(sec*1000)
   return (day.format(ms)===day.format(origin)?'':day.format(ms)+' ')+time.format(ms)
 }
 return <div className="cr-report">
   <header><div><span className="cr-kicker">{data.room} &middot; {day.format(origin)} &middot; IST</span><h3>Recording summary</h3></div>
   <span className="cr-done">Scan complete</span></header>
   <dl className="cr-grid">
     <Fact label="Recording start" value={when(0)}/>
     <Fact label={report.estimatedEnd?'Last sample':'Recording end'} value={when(all.to)}/>
     <Fact label="First detection" value={when(all.first)}/>
     <Fact label="Last detection" value={when(all.last)}/>
   </dl>
   <Presence block={all} role={role}/>
   {!classes.length&&<div className="cr-note"><strong>Schedule &middot; Unknown</strong>
     <p>{report.timetableUnavailable?'Timetable unavailable.':'No matching period.'}</p>
   </div>}
   {classes.map((b,i)=>{
     const s=b.saved
     const {arrival,departure}=timing(b)
     return <div key={i} className="cr-class">
       <span className="cr-kicker">Class report &middot; {b.period}</span>
       <h3>{b.assigned_teacher||'Scheduled class'}</h3>
       <dl className="cr-grid">
        <Fact label="Scheduled class start" value={when(b.from)}/>
        <Fact label="Scheduled end" value={when(b.to)}/>
        <Fact label="First detection" value={when(b.first)} hint={arrival}/>
        <Fact label="Last detection" value={when(b.last)} hint={departure}/>
       </dl>
       <Presence block={b} role={role} scheduled/>
       {!s&&<p>Based on the current timetable.</p>}
     </div>
   })}
   {!data.sessions?.length&&!report.timetableUnavailable&&onSaved&&<AddPeriod data={data} report={report} onSaved={onSaved}/>}
   <button className="cr-download" onClick={()=>download(data,report,run)}>Excel summary</button>
   <p className="cr-caution">{sampled?'Sampled estimate. ':''}Verify gaps before marking absence.</p>
 </div>
}
export default function RecordingReport({run,data,stale}){
 const [result,set]=useState(null),[attempt,retry]=useState(0)
 useEffect(()=>{
   const ctl=new AbortController()
   readReport(run,data,ctl.signal).then(report=>{if(!ctl.signal.aborted)set({report})}).catch(()=>{if(!ctl.signal.aborted)set({failed:true})})
   return ()=>ctl.abort()
 },[run,data,attempt])
 if(result?.failed)return <p role="alert">We could not read all saved samples. <button onClick={()=>{set(null);retry(x=>x+1)}}>Try again</button></p>
 if(!result)return <p role="status">Reading the full recording report...</p>
 return <ReportBody data={data} report={result.report} run={run} onSaved={stale?null:()=>{set(null);retry(x=>x+1)}}/>
}
