import {useEffect, useState} from 'react'
import './simulation.css'

const time = value => value ? new Date(value).toLocaleString('en-IN', {
  timeZone:'Asia/Kolkata', dateStyle:'medium', timeStyle:'medium'
}) : '—'

function Room({feed,report=false}) {
  const s = feed.summary
  const stats = s?.presence_summary
  const online = feed.health === 'Online'
  return <article>
    <div className="rowCP"><h3>{feed.room}</h3><strong data-health={feed.health}>{feed.health}</strong></div>
    {!report && <>
    <progress aria-label={feed.room+' elapsed'} max={1200} value={feed.second}/>
    <p>{feed.second}s / 1200s · {feed.retries ?? 0} retries</p>
    <p>Last frame · {time(feed.last_good)} IST</p>
    {online && <p>Teacher present · <b>{feed.presence}</b> <span className={'cp-badge '+feed.confidence.colour}>{feed.confidence.text}</span></p>}
    {['Reconnecting','Stale','Frozen','Failed'].includes(feed.health) && <p role="status">No data · {feed.health==='Failed'?'worker stopped':'retrying automatically'}</p>}
    </>}
    {s && <>
      <p>{s.period} · {s.teacher}</p>
      <p>Start · {s.status}<br/>End · {s.end_assessment.status}</p>
      <p>{stats.detected_minutes} min detected · {stats.coverage_percent}% of period covered</p>
      {feed.health==='Complete' && <p>Missing · {stats.missing_minutes} min<br/>Presence · {stats.meets_75==null?'No data':stats.class_presence_percent+'% · '+(stats.meets_75?'Meets 75%':'Below 75%')}</p>}
    </>}
  </article>
}

export default function Simulation({api,reportsOnly=false}) {
  const [data,setData]=useState({rooms:[]})
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [revision,refresh]=useState(0)
  useEffect(()=>{
    let gone=false,timer
    async function poll(){
      try{
        const next=await api('/simulation')
        if(gone)return
        setData(next)
        setError('')
        timer=setTimeout(poll,next.running?400:4000)
      }catch(e){
        if(!gone){setError(e.message);timer=setTimeout(poll,3000)}
      }
    }
    poll()
    return ()=>{gone=true;clearTimeout(timer)}
  },[api,revision])
  async function change(action){
    setBusy(true)
    try{await api('/simulation/'+action,{method:'POST'})}
    catch(e){setError(e.message)}
    finally{setBusy(false);refresh(v=>v+1)}
  }
  return <SimulationView {...{data,error,busy,change,reportsOnly}}/>
}

export function SimulationView({data,error,busy,change,reportsOnly=false}) {
  const rooms=reportsOnly ? data.rooms.filter(r=>r.health==='Complete' && r.summary) : data.rooms
  if(reportsOnly && !error && !rooms.length && !data.running)return null
  return <section className="room-watch simCP" aria-label={reportsOnly?'Simulation reports':'Synthetic monitoring'}>
    {reportsOnly ? <>
      <h2>Simulation reports</h2>
      <p>Synthetic data · Separate from recording history and exports. Clearing the simulation removes these results.</p>
      {data.running && <p role="status">Simulation running. Each room appears here when complete.</p>}
    </> : <>
    <div className="rowCP"><h2>Two-room simulation</h2>
      <button disabled={busy} onClick={()=>change(data.rooms.length?'stop':'start')}>
        {data.running?'Stop and clear':data.rooms.length?'Clear results':'Start simulation'}
      </button>
    </div>
    <p>Generated frames and scores · 30× speed · 40 seconds · No camera access. Demo resumes after restart. Clear results to remove saved progress.</p>
    </>}
    {error && <p role="alert">Status unavailable. {error}</p>}
    {!error && <div className="simGrid">{rooms.map(r=><Room key={r.room} feed={r} report={reportsOnly}/>)}</div>}
    {!error && rooms.length>0 && ['Class Start Report','Early End Report'].map(title=>{
      const rows=rooms.flatMap(r=>(r.summary?.events||[]).filter(e=>e.report===title).map(e=>({r,e})))
      return <div key={title} aria-live="polite">
        <h3>{title}</h3>
        {!rows.length && <p>No confirmed events</p>}
        {rows.map(({r,e})=><article key={r.room+e.confirmed_at}>
          <strong>{e.status} · {e.room} · {e.period} · {e.teacher}</strong>
          <p>Scheduled {time(e.scheduled)} IST · Actual {e.actual?time(e.actual):'Not attended'} {e.minutes!=null && '· '+e.minutes+' min '+(e.status==='Late start'?'late':'early')}</p>
          <p>Confirmed {time(e.confirmed_at)} IST {e.return_time && '· Returned '+time(e.return_time)+' IST'}</p>
          {e.evidence.map(id=><figure key={id}><img src={'data:image/png;base64,'+r.evidence[id]} alt={'Synthetic evidence at '+id+' seconds'}/><figcaption>{id}s</figcaption></figure>)}
        </article>)}
      </div>
    })}
  </section>
}
