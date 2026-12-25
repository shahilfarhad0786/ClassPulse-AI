import {useRef,useState,useEffect} from 'react'
const paths={
 Overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 Studio:'M3 6h12v12H3z M15 10l6-4v12l-6-4',
 Recordings:'M4 3h16v18H4z M10 9l5 3-5 3z',
 Timetable:'M3 5h18v16H3z M3 10h18 M8 3v4 M16 3v4 M8 14h2 M14 14h2 M8 17h2',
 Reports:'M5 3h10l4 4v14H5z M14 3v5h5 M9 12h6 M9 16h5',
 Model:'M3 3v18h18 M6 15l5-6 4 3 6-8',
 Rooms:'M4 21V4h12v17 M16 10h4v11 M2 21h20 M8 8h4 M8 12h4 M9 21v-5h3v5',
 bell:'M5 17h14l-2-4V9a5 5 0 00-10 0v4z M10 20q2 2 4 0 M12 2v2',
 exit:'M10 4H4v16h6 M9 12h12 M16 7l5 5-5 5', refresh:'M20 11a8 8 0 10-2 6 M20 5v6h-6',
 arrow:'M5 12h14 M14 7l5 5-5 5', close:'M6 6l12 12 M18 6L6 18',
 download:'M12 3v12 M7 10l5 5 5-5 M4 16v5h16v-5'}
export function Icon({name}){return <svg width="19" height="19" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>}
const titles={Overview:'Classroom overview',Recordings:'Recordings',Studio:'Live Monitoring',Timetable:'Timetable',Reports:'Class reports'}
function events(rows){return rows.flatMap(r=>(r.assessment.events||[]).map(e=>({...e,room:r.room,period:r.assessment.period})))}
export default function Shell({children,page,open,rows,status,logout,reload,error}){
 const popup=useRef(null),alerts=events(rows)
 const [now,setNow]=useState(()=>new Date())
 useEffect(()=>{const t=setInterval(()=>setNow(new Date()),60000);return ()=>clearInterval(t)},[])
 return <main className="dash">
 <aside className="side">
 <div className="identity"><span className="cpLogo"><img src="/classpulse.webp" alt=""/></span>ClassPulse <b>AI</b></div>
 <nav aria-label="Main navigation">{Object.keys(titles).map(k=><div key={k}>
 {['Overview','Reports'].includes(k)&&<small>{k==='Overview'?'Workspace':'Insights'}</small>}
 <button aria-current={page===k?'page':undefined} onClick={()=>open(k)}><Icon name={k}/>{k==='Overview'?k:titles[k]}</button></div>)}</nav>
 <div className="account"><small><i className={status==='Backend connected'?'online':''}/>{status}</small>
 <div className="rowCP"><b className="avatar">A</b><strong>Admin</strong><button title="Sign out" aria-label="Sign out" onClick={logout}><Icon name="exit"/></button></div></div>
 </aside>
 <div className="contentCP">
 <div className="barCP"><span>ClassPulse　 /　 <b>{titles[page]}</b></span><time><Icon name="Timetable"/>{now.toLocaleDateString('en-IN',{weekday:'short',day:'numeric',month:'short',year:'numeric',timeZone:'Asia/Kolkata'})} · IST</time>
 <button title="Refresh data" aria-label="Refresh data" onClick={reload}><Icon name="refresh"/></button>
 <button title="Reported events" aria-label={'Reported events '+alerts.length} onClick={()=>popup.current.showModal()}><Icon name="bell"/>{alerts.length>0&&<sup>{alerts.length}</sup>}</button>
 <button className="mobileExit" onClick={logout}>Sign out</button></div>
 <dialog ref={popup} aria-label="Reported events"><div className="rowCP"><h2>Reported events</h2><button aria-label="Close" onClick={()=>popup.current.close()}><Icon name="close"/></button></div>
 {error?<p>{error}</p>:!alerts.length?<p>No events in saved reports.</p>:alerts.map((e,i)=><div key={i} className="lineCP"><b>{e.room} · {e.period}</b><small>{e.report} · {e.status}</small></div>)}
 <button onClick={()=>{popup.current.close();open('Reports')}}>View reports</button></dialog>
 <div className="bodyCP"><div className="rowCP titleCP"><h1>{titles[page]}</h1>
 {page==='Overview'&&<button className="ctaCP" onClick={()=>open('Recordings')}><Icon name="Recordings"/>Analyze video</button>}</div>
 {children}</div></div></main>
}

