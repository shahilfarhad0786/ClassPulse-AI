import CameraBoard from './CameraBoard.jsx'
import Simulation from './Simulation.jsx'
import Precision from './Precision.jsx'

import Seats from './Seats.jsx'
import RecordingReport from './RecordingReport.jsx'
import {useState,useEffect} from 'react'

import './classroom.css'

const clock=s=>s==null?'—':[Math.floor(s/3600),Math.floor(s/60)%60,Math.floor(s)%60].map(x=>String(x).padStart(2,'0')).join(':')

const ist=x=>x?new Date(x).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'medium'}):'—'

function scanError(message){
 if(!message)return ''
 const match=/^Frame (\d+): timestamp aage nahi badha\.$/.exec(message)
 if(match)return 'Frame '+match[1]+' arrived out of order. This scan stopped before completion. Start a new scan using the saved recording.'
 if(message.startsWith('Video open nahi hui'))return 'The video could not be opened.'
 if(message.includes('timestamp invalid hai'))return 'A frame has an invalid timestamp.'
 if(message.includes('koi frame read nahi hua'))return 'The recording contains no readable frames.'
 return message
}
const running=x=>['starting','running'].includes(x)

const modes=[['adaptive','Fast Scan+','Adaptive sampling'],['detailed','Detailed','Every second'],['live','Live replay','Every frame']]

async function api(path,options={}){

 const response=await fetch(path,{cache:'no-store',...options})

 const d=await response.json()

 if(!response.ok)throw Error(typeof d.detail==='string'?d.detail:'Check your login and recording settings.')

 return d

}

export function RecentRuns(){

 const [rows,set]=useState([])

 useEffect(()=>{

  let disposed=false,timer

  const poll=async()=>{try{const v=await api('/classroom');if(!disposed)set(v)}catch{}finally{if(!disposed)timer=setTimeout(poll,4000)}}

  poll();return()=>{disposed=true;clearTimeout(timer)}

 },[])

 if(!rows.length)return null

 return <details className="cp-recent"><summary>Recent scans ({rows.length})</summary>

 {rows.map(x=><a key={x.run} href={'?recording='+x.video+'&run='+x.run+'#teacher-run'}>{x.room} · {x.mode} · {x.state} {running(x.state)&&x.progress!=null?x.progress.toFixed(1)+'%':''}</a>)}</details>

}

function Events({run,events,type}){

 const items=events.filter(x=>x.report===type)

 return <div className="cp-events"><h4>{type} · {items.length}</h4>

 {items.length===0&&<small>No confirmed exceptions</small>}

 {items.map((e,i)=><div key={i}><strong>{e.status}</strong> · {e.teacher}

 <p>Scheduled {ist(e.scheduled)} · Actual {e.actual?ist(e.actual):'Not attended'} {e.minutes!=null?' · '+e.minutes+' min':''}</p>

 <p>Confirmed {ist(e.confirmed_at)} {e.return_time?' · Returned '+ist(e.return_time):''}</p>

 {e.evidence?.map((n,j)=><a key={n} target="_blank" rel="noreferrer" href={'/classroom/'+run+'/evidence/'+n}>Evidence · {clock(e.evidence_seconds[j])} </a>)}

 {!e.evidence?.length&&<small>Images disabled · Video offsets {e.evidence_seconds.map(clock).join(', ')}</small>}</div>)}</div>

}

function Summary({s,run}){



 return <article className="cp-period">

 <h3>{s.period} · {s.teacher}</h3>

 <p>{s.room} · {ist(s.scheduled_start)} – {ist(s.end_assessment.scheduled_end)} IST</p>

 <p>{s.status} &middot; {s.end_assessment.status} &middot; Estimated presence {s.presence_summary.detected_minutes} min</p>
 {s.presence_summary.class_presence_percent!=null&&<p>Presence ratio {(s.presence_summary.class_presence_percent/100).toFixed(4)} · {s.presence_summary.class_presence_percent.toFixed(2)}% · Meets 75%? {s.presence_summary.meets_75?'YES':'NO'}</p>}
 {!s.events.some(e=>e.return_time)&&s.temporary_gaps?.length>0&&<details className="cp-recent"><summary>{s.temporary_gaps.length} temporary gaps with a later detection · review</summary>{s.temporary_gaps.map(g=><p key={g.actual}>{ist(g.actual)} → {ist(g.return_time)} · {Math.round((Date.parse(g.return_time)-Date.parse(g.actual))/1000)} s</p>)}</details>}

 <div className="cp-eventgrid">{['Class Start Report','Early End Report'].map(type=><Events key={type} events={s.events} run={run} type={type}/>)}</div>

 </article>

}

function Frames({run,total,jump,locked}){

 const [page,set]=useState(0),[rows,fill]=useState([])

 useEffect(()=>{let old=false;api('/classroom/'+run+'/page/'+page).then(v=>{if(!old)fill(v)}).catch(()=>{if(!old)fill([])});return()=>{old=true}},[run,page])

 return <details className="cp-table"><summary>Frame results · {total.toLocaleString()} rows</summary>

 <button disabled={!page} onClick={()=>set(page-1)}>Previous</button> Page {page+1} of {Math.ceil(total/100)} <button disabled={(page+1)*100>=total} onClick={()=>set(page+1)}>Next</button>

 <table><thead><tr><th>Frame</th><th>Review time (s)</th><th>Teacher present</th><th>Confidence</th><th>Track IDs</th><th>Detector</th>{rows?.[0]?.[13]&&<th>Tracking state</th>}</tr></thead>

 <tbody>{rows.map(r=><tr key={r[0]}><td>{r[0]}</td><td><button type="button" disabled={locked} title="Open in Precision Analysis" onClick={()=>jump(Number(r[1]))}>{r[1]}</button></td><td>{r[3]}</td><td><b className={'cp-badge '+r[5]}>{r[4]==='N/A'?'N/A':r[4]+'%'}</b></td><td>{r[10]||'—'}</td><td>{r[12]||"V4"}</td>{r[13]&&<td>{r[13]}</td>}</tr>)}</tbody></table></details>

}

export function blurAll(mode,row){
 return mode!=='off' && !(mode==='faces' && row?.face_count>0)
}

export function DetectionPreview({data,privacy}){
 const [held,hold]=useState(null)
 const row=held||data, f=row.frame, b=f.box
 const found=f.present==='YES', assisted=f.detector==='SSDLite'||f.tracking_state==='Weak match'
 const color=found?(assisted?'#ffd17c':'#67f2ca'):'#f1f5f9'
 const ids=f.track_ids||[]
 const state=f.tracking_state||(found?'Detected':'No match')
 const tag=(ids.length?'#'+ids[0]+' · ':'')+(assisted&&f.detector==='SSDLite'?'Person ':'')+f.text
 return <section className="cp-live-preview" style={{background:'#122c3e',color:'white',borderRadius:14,padding:14,margin:'16px 0'}}>
 <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',gap:10,flexWrap:'wrap',marginBottom:10}}>
 <strong style={{color:'#fff'}}>{held?'Frozen preview':'Live detection'} · {clock(row.seconds)}</strong>
 <button type="button" style={{background:'#f2f6f8',color:'#18384e',padding:'7px 14px',height:'auto'}} onClick={()=>hold(held?null:data)}>{held?'Back to live':'Freeze preview'}</button></div>
 <div className="cp-camera" style={{position:'relative',aspectRatio:'16/9',overflow:'hidden',borderRadius:9,background:'#091c27'}}>
 <img alt="Analysed video sample" key={privacy+String(blurAll(privacy,row))} className={blurAll(privacy,row)?'cp-screen-blur':''} src={'data:image/jpeg;base64,'+row.preview}/>
 {found&&b?.length===4&&<div style={{position:'absolute',left:b[0]*100+'%',top:b[1]*100+'%',width:(b[2]-b[0])*100+'%',height:(b[3]-b[1])*100+'%',border:'3px solid '+color,boxSizing:'border-box',boxShadow:'0 0 0 1px #152335'}}>
 <span style={{position:'absolute',[b[0]>.65?'right':'left']:0,[b[1]>.13?'bottom':'top']:b[1]>.13?'100%':0,whiteSpace:'nowrap',fontWeight:700,fontSize:13,padding:'3px 7px',color:'#132d3f',background:color}}>{tag}</span></div>}
 </div>
 <div style={{display:'flex',gap:'8px 18px',alignItems:'center',flexWrap:'wrap',marginTop:10,fontSize:14}}>
 <strong style={{color}}>{state}</strong><span>{row.exam?'Invigilator':'Teacher'} · {found?'Candidate':'No confirmed match'}</span>
 <span>{f.detector}</span><b className={'cp-badge '+f.colour}>{f.text}</b>{ids.length>0&&<span>Track {ids.join(', ')}</span>}
 <span>Sample {row.frames}</span><span>TEACHER PRESENT · {f.present}</span></div>
 <div style={{color:'#c0d7e5',marginTop:6,fontSize:13}}>{held?'Analysis continues in the background.':'Sampled preview · Confidence is per detection.'}</div>
 <progress aria-label="Analysis progress" max="100" value={data.progress??undefined}/></section>
}


export default function Classroom({video,ready,saved,onBusy}){

 const q=new URLSearchParams(location.search)

 const [run,setRun]=useState(q.get('recording')===video?q.get('run'):null)

 const [rescan,setRescan]=useState(false)
 const [privacy,setPrivacy]=useState('full')
 const [exam,setExam]=useState(false)

 const [strict,setStrict]=useState(false)
 const [sensitive,setSensitive]=useState(true)

 const [mode,select]=useState('adaptive'),[speed,setSpeed]=useState(1),[consent,setConsent]=useState(false)

 const [data,setData]=useState(null),[error,notice]=useState(''),[posting,post]=useState(false)

 const [tracking,setTracking]=useState(false)
 const [clip,setClip]=useState({start:0,pos:0,len:60,id:0})
 const [autoSeats,setAuto]=useState(true)
 const [manual,setManual]=useState(false)
 const [seats,markSeats]=useState(()=>{try{return JSON.parse(localStorage.getItem('seats:'+video))||[]}catch{return []}})
 function changeSeats(z){markSeats(z);setRescan(true);try{localStorage.setItem('seats:'+video,JSON.stringify(z))}catch{}}
 const busy=posting||running(data?.state)||tracking
 function jump(t){
   if(busy||!Number.isFinite(t)||t<0)return
   if(!window.confirm('Start a new clip here? This resets the current clip selection. Save any clip results first.'))return
   const start=Math.max(0,Math.floor(t)-10)
   const len=Math.min(60,Math.max(Math.floor(t-start)+1,Math.ceil((data.duration||start+60)-start)))
   setClip({start,len,pos:Math.floor((t-start)*10)/10,id:clip.id+1})
   document.getElementById('clip-review')?.scrollIntoView({block:'start'})
 }
 useEffect(()=>{onBusy(busy)},[busy,onBusy])
 const stale=data?.state==='complete' && saved && (data.room!==saved.room || Date.parse(data.origin)!==Date.parse(saved.start+'+05:30'))

 useEffect(()=>{

  if(!run||!/^[a-f0-9]{32}$/.test(run))return

  let disposed=false,timer

  const poll=async()=>{try{

   const row=await api('/classroom/'+run+(privacy==='faces'?'?faces=true':''))

   if(disposed)return

   setData(row);notice('')

   if(running(row.state))timer=setTimeout(poll,row.mode==='live'?180:800)

  }catch(e){if(!disposed){notice(e.message);timer=setTimeout(poll,4000)}}}

  poll();return()=>{disposed=true;clearTimeout(timer)}

 },[run,privacy])

 async function start(){

  notice('');post(true)

  try{

   const res=await api('/videos/'+video+'/classroom',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,speed,threshold:exam ? 0.25 : 0.10,seats:manual?seats:[],auto_seats:autoSeats,reuse:!rescan,exam,sensitive:exam&&sensitive,strict:exam&&sensitive&&strict,evidence:consent})})

   if(res.reused){setData(await api('/classroom/'+res.run));notice('Saved report opened.')}else setData({state:'starting',mode});setRun(res.run)

   history.replaceState(null,'','?recording='+video+'&run='+res.run+'#teacher-run')

  }catch(e){notice(e.message)}finally{post(false)}

 }

 const f=data?.frame

 return <section className="cp-teacher" id="teacher-run">

 <div className="rowCP"><h2>{exam?'Invigilator scan':'Teacher scan'}</h2>
 <label className="cp-check">Preview privacy
 <select aria-label="Preview privacy" style={{width:'auto',minWidth:138}} value={privacy} onChange={e=>setPrivacy(e.target.value)}>
 <option value="full">Full blur</option><option value="faces">Faces only</option><option value="off">Off</option>
 </select></label></div>
 {privacy==='faces'&&<p role="status">{data?.face_error?'Preview hidden. Face detection unavailable.':data?.face_count===0?'Full blur active. No faces located.':data?.face_count>0?'Face regions blurred. Small or hidden faces may be missed.':'Locating faces. Full blur stays on until ready.'}</p>}
 
 <fieldset disabled={busy} className="cp-controls">
 <details><summary>Seat filter &middot; {autoSeats?'Automatic':manual?'Manual':'Off'}</summary>
 <label><input type="checkbox" disabled={busy} checked={autoSeats} onChange={e=>{setAuto(e.target.checked);setRescan(true)}}/> Detect seating rows automatically</label>
 <label><input type="checkbox" disabled={busy} checked={manual} onChange={e=>{setManual(e.target.checked);setRescan(true)}}/> Add manual exclusions</label>
 {manual&&<Seats video={video} seats={seats} change={changeSeats} busy={busy}/>}</details>

 <div className="cp-choices" style={{gridTemplateColumns:"repeat(auto-fit,minmax(145px,1fr))"}}>{modes.map(([id,a,b])=><button type="button" key={id} aria-pressed={mode===id} onClick={()=>select(id)}><strong>{a}</strong><small>{b}</small></button>)}</div>

 {mode==='live'&&<p>Simulated live stream · Every frame is analysed in order. Playback may lag on slower devices. Automatic seat filtering uses pose checks when available. Open Overview for all rooms.</p>}
 {mode==='live'&&<label>Target playback <select value={speed} onChange={e=>setSpeed(+e.target.value)}>{[1,2,5,10].map(n=><option key={n} value={n}>{n}×</option>)}</select></label>}

 <label className="cp-check"><input type="checkbox" checked={exam} onChange={e=>{setExam(e.target.checked);if(mode!=='live')select(e.target.checked?'adaptive':'detailed')}}/> Exam hall · up to 2 invigilators</label>

 {!exam&&mode!=='live'&&<p>{mode==='detailed'?'Teacher tracking · 1 sample per second · Colour, motion and distance checks':'Fast Scan+ checks consecutive teacher matches. Detailed also checks nearby people.'}</p>}
 <details><summary>Scan settings</summary>
 {exam&&<label className="cp-check"><input type="checkbox" checked={sensitive} onChange={e=>setSensitive(e.target.checked)}/> Recheck missed frames</label>}
 {exam&&sensitive&&mode==='detailed'&&<small>Checks every second. Weak matches can only continue an established track.</small>}
 {exam&&sensitive&&<label className="cp-check"><input type="checkbox" checked={strict} onChange={e=>setStrict(e.target.checked)}/> Reduce false alarms</label>}
 {exam&&sensitive&&strict&&<small>Cross-checks weak V8 detections. Some invigilators may be missed.</small>}

 </details>
 <label className="cp-check"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/> I have permission to save event screenshots.</label>

 {data?.state==='complete'&&<label className="cp-check"><input type="checkbox" checked={rescan} onChange={e=>setRescan(e.target.checked)}/> Run a fresh scan</label>}
 <button className="cp-go" disabled={!ready} onClick={start}>Start {modes.find(x=>x[0]===mode)[1].toLowerCase()} →</button></fieldset>

 <div id="clip-review" style={{scrollMarginTop:80}}>
 <Precision key={clip.id} clip={clip} video={video} onBusy={setTracking} disabled={posting||running(data?.state)}/>
 </div>
 {error&&<p role="alert">{error}</p>}

 {data&&<div className="cp-output">
 {stale&&<p role="alert">Previous scan · Run again to use the saved details.</p>}
 {data.state==='complete'&&<RecordingReport key={run} run={run} data={data} stale={stale}/>}
 {data.state!=='complete'&&<>
 <div className="rowCP"><h3>{[data.room,data.mode,data.state].filter(Boolean).join(' / ')}</h3>

 {busy&&<button onClick={()=>api('/classroom/'+run+'/stop',{method:'POST'}).catch(e=>notice(e.message))}>Stop</button>}</div></>}

 {data.state==='interrupted'&&<p>Scan interrupted. Try again.</p>}

 {data.state==='starting'&&<p>Loading local detector…</p>}

 {data.error&&<p role="alert">{scanError(data.error)}</p>}

 {(data.state==='running'||data.state==='starting'||data.preview||data.face_error)&&
 <div role="group" aria-label="Preview blur options" style={{display:'flex',gap:8,alignItems:'center',flexWrap:'wrap',margin:'12px 0',padding:12,border:'1px solid #ccdae4',borderRadius:12,background:'#f1f6fa'}}>
 <strong style={{color:'#18384e',marginRight:6}}>Preview privacy</strong>
 {['full','faces','off'].map((id,i)=><button type="button" key={id} aria-pressed={privacy===id}
 onClick={()=>setPrivacy(id)} style={{background:privacy===id?'#235b79':'white',color:privacy===id?'white':'#18384e',border:'1px solid #9db6c6',padding:'8px 14px',height:'auto',borderRadius:8,fontWeight:600}}>
 {['Full blur','Faces only','Off'][i]}</button>)}
 {privacy==='faces'&&<small role="status" style={{color:'#18384e'}}>{data.face_error?'Preview hidden. Face detection unavailable.':data.face_count===0?'No faces found. Full blur active.':data.face_count>0?'Small or hidden faces may be missed.':'Locating faces...'}</small>}
 </div>}
 {data.state==='running'&&data.preview&&f&&<DetectionPreview key={run+privacy} data={data} privacy={privacy}/>}
 {data.state==='running'&&(data.sessions?.length>0||data.upcoming?.length>0)&&<div className="live-board">
 <h3>Live class status</h3>
 {data.upcoming?.length>0&&<details><summary>Upcoming periods ({data.upcoming.length})</summary>{data.upcoming.map(u=><p key={u.start}>{u.period} · {ist(u.start)} · Scheduled</p>)}</details>}
 {data.sessions.map((s,i)=><Summary key={i} run={run} s={s}/>)}
 </div>}
 {f&&<>
 {data.state==='complete'&&<div className="cp-links"><a href={'/review.html?run='+run}>Review timeline</a><a href={'/classroom/'+run+'/frames'}>Frame CSV</a>{data.sessions?.length>0&&<a href={'/classroom/'+run+'/workbook'}>Event log</a>}<button onClick={()=>window.print()}>Print / Save PDF</button></div>}
 <details className="cr-details" key={data.state} open={data.state!=='complete'}><summary>{data.state==='complete'?'Scan details':'Scan in progress'}</summary>

 <progress max="100" value={data.progress??undefined}/>

 <p>{data.progress?.toFixed(1)}% &middot; {data.frames.toLocaleString()} samples &middot; {data.device}{data.hardware&&data.hardware!==data.device?' / '+data.hardware:''} &middot; {clock(data.elapsed)} elapsed {data.eta>0&&<> &middot; ETA {clock(data.eta)}</>}</p>
 {data.source_width>0&&<small>Source {data.source_width} × {data.source_height} · {data.source_fps.toFixed(2)} fps · Original proportions preserved{(data.source_height<360||data.source_fps<2)?' · Low detail or frame rate. Review alerts manually.':''}</small>}
 {data.gpu_retry&&<p role="status">GPU processing failed. The scan restarted on CPU.</p>}
 {data.setup_seconds!=null&&<p>{data.scan_rate!=null&&<strong>{data.scan_rate.toFixed(1)}&times; real time &middot; </strong>}Model setup {data.setup_seconds.toFixed(1)} s &middot; Waiting for video frames {data.decode_wait_seconds.toFixed(1)} s</p>}
 <small>V4 entry {Math.round(data.threshold*100)}%{data.secondary_threshold?' / V8 entry '+data.secondary_threshold*100+'% / '+data.fallback_count+' second checks':''}</small>

 {data.teacher_tracking&&<p>Teacher tracking · {f?.tracking_state} · Track {f?.track_ids?.[0]??'–'} · {data.assists} assisted samples · {data.recoveries} recoveries</p>}
 {data.teacher_tracking&&<small>NO means no confirmed match. Verify gaps in Review timeline.</small>}
 {data.pose_state&&<p>Pose check &middot; {data.auto_seats?data.pose_state:'Off'} {data.pose_checks>0&&data.auto_seats?'('+data.pose_checks+' frames)':''} &middot; Visual matches after gaps &middot; {data.visual_returns}</p>}
 {data.auto_seats&&<p>Seat filter &middot; {data.seat_filtered} candidates filtered. Review seated teachers.</p>}
 {data.strict&&<p>False alarm filter on</p>}
 {data.exam&&<p>Exam hall · Tracks {f?.track_ids?.join(', ')||'—'} · {data.recoveries} recovery matches.</p>}

 {(!data.preview||data.state!=="running")&&<div className="cp-view">{data.preview&&<div className="cp-camera"><img key={privacy+String(blurAll(privacy,data))} className={blurAll(privacy,data)?'cp-screen-blur':''} src={'data:image/jpeg;base64,'+data.preview} alt="Latest analysed frame with highest scoring teacher box"/>{privacy!=='off'&&f.box?.length===4&&<i aria-hidden="true" style={{left:f.box[0]*100+'%',top:f.box[1]*100+'%',width:(f.box[2]-f.box[0])*100+'%',height:(f.box[3]-f.box[1])*100+'%'}}/>}</div>}

 <div><small>{data.state==='complete'?'Last sample':'Current sample'} · {data.exam?'Invigilator candidate':'Teacher candidate'}</small><h2>{f.present}</h2><small>{f.detector==='SSDLite'?'Person confidence':'Confidence'}</small><b className={'cp-badge '+f.colour}>{f.text}</b><small>Video clock</small><b>{clock(data.seconds)}</b><small>Camera time · IST</small><b>{ist(f.at)}</b></div></div>}


 </details>
 {data.state!=='complete'&&!data.sessions.length&&<p>No active period.</p>}
 {data.state==='complete'&&data.sessions.length>0&&<details className="cr-details"><summary>Class events and evidence</summary>
 {data.sessions.map((s,i)=><Summary key={i} run={run} s={s}/>)}</details>}
 {data.state==='complete'&&<Frames jump={jump} locked={busy} key={run} run={run} total={data.frames}/>}



 </>}

 </div>}</section>

}





export function SimulationReports(){
 return <Simulation api={api} reportsOnly/>
}

export function LiveBoard({slots}){
 return <><CameraBoard api={api}/><ReplayBoard slots={slots}/><Simulation api={api}/></>
}
function ReplayBoard({slots}){
 const [feeds,setFeeds]=useState([])
 const [error,setError]=useState('')
 useEffect(()=>{
  let gone=false,timer
  async function update(){
   try{const rows=await api('/live-board')
    if(!gone){setFeeds(rows);setError('')}
   }catch(e){if(!gone)setError(e.message)}
   if(!gone)timer=setTimeout(update,800)
  }
  update()
  return ()=>{gone=true;clearTimeout(timer)}
 },[])
 const connected=new Set(feeds.flatMap(f=>[...(f.sessions||[]),...(f.upcoming||[])].map(s=>JSON.stringify([f.room.toLowerCase(),s.period,Date.parse(s.scheduled_start||s.start)]))))
 const idle=slots.filter(s=>!connected.has(JSON.stringify([s.room.toLowerCase(),s.period,Date.parse(s.start)])))
 return <section className="room-watch" aria-label="Live room status">
  <div className="rowCP"><h2>Scheduled rooms</h2><b>{feeds.filter(f=>running(f.state)).length} / 2 live</b></div>
  <p>In Recordings, save the room and start time, then choose Live replay. Open a second tab for another room.</p>
  {error&&<p role="alert">Status unavailable. {error}</p>}
  {!slots.length&&!feeds.length&&<p>Add a timetable period to begin.</p>}
  {feeds.map(f=><article key={f.run}>
   <div className="rowCP"><h3>{f.room} · {f.state}</h3>
   <a href={'?recording='+f.video+'&run='+f.run+'#teacher-run'}>Open replay</a>
   {running(f.state)&&<button onClick={()=>api('/classroom/'+f.run+'/stop',{method:'POST'}).catch(e=>setError(e.message))}>Stop replay</button>}</div>
   {f.error&&<p role="alert">{f.error}</p>}
   {f.frame&&<p>{ist(f.frame.at)} · Teacher present <strong>{f.frame.present}</strong> <span className={'cp-badge '+f.frame.colour}>{f.frame.text}</span> · {f.device}</p>}
   {f.sessions?.map(s=><Summary key={s.scheduled_start} run={f.run} s={s}/>)}
   {f.upcoming?.map(s=><p key={s.start}>{s.period} · {ist(s.start)} · Scheduled</p>)}
  </article>)}
  {idle.map(s=><p className="idle-period" key={s.room+s.start+s.period}>{s.room} · {s.period} · {ist(s.start)} · {s.assigned_teacher} · No active replay</p>)}
 </section>
}
