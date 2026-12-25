import {useEffect,useState} from 'react'

const ist = stamp => stamp ? new Date(stamp).toLocaleString('en-IN',{
  timeZone:'Asia/Kolkata', dateStyle:'medium', timeStyle:'medium'
})+' IST' : '—'

export function CameraRows({feeds}){
  if(!feeds.length)return null
  const sessions=feeds.flatMap(r=>[r.latest_result,r.summary].filter(Boolean))
  return <section className="room-watch simCP" aria-label="Camera monitoring">
    <div className="rowCP"><h2>Camera monitoring</h2>
      <b>{feeds.filter(f=>f.health==='Online').length} / {feeds.length} online</b>
    </div>
    <div className="simGrid">{feeds.map(f=>{
      const s=f.summary||f.latest_result
      return <article key={f.room}>
        <div className="rowCP"><h3>{f.room}</h3><strong data-health={f.health}>{f.health}</strong></div>
        {f.device&&<p>Analysis · {f.device} · Pose {f.pose}</p>}
        <p>Last valid frame · {ist(f.last_good)}</p>
        <p>{f.retries} retries · {f.dropped} dropped frames</p>
        {f.summary?<p>Teacher present · <strong>{f.presence}</strong> <span className={'cp-badge '+f.confidence?.colour}>{f.confidence?.text}</span></p>:<p>No active period</p>}
        {s&&<>
          <p>{f.summary?'Current':'Last completed'} · {s.period} · {s.teacher}</p>
          <p>{s.status} · {s.end_assessment.status}</p>
          <p>{s.presence_summary.detected_minutes} min detected · {s.presence_summary.coverage_percent}% of period covered</p>
          {!f.summary&&<p>75% target · {s.presence_summary.meets_75==null?'No data':s.presence_summary.meets_75?'Met':'Below target'}</p>}
        </>}
      </article>
    })}</div>
    {['Class Start Report','Early End Report'].map(title=>{
      const events=sessions.flatMap(s=>s.events.filter(e=>e.report===title))
      return <div key={title} aria-live="polite">
        <h3>{title}</h3>
        {!events.length&&<p>No confirmed events</p>}
        {events.map(e=><article key={JSON.stringify([e.room,e.period,e.confirmed_at])}>
          <strong>{e.room} · {e.period} · {e.teacher} · {e.status}</strong>
          <p>Scheduled {ist(e.scheduled)} · Actual {e.actual?ist(e.actual):'Not attended'}</p>
          <p>Confirmed {ist(e.confirmed_at)} {e.minutes!=null&&' · '+e.minutes+' min '+(e.status==='Late start'?'late':'early')}</p>
          {e.return_time&&<p>Returned {ist(e.return_time)}</p>}
        </article>)}
      </div>
    })}
    <small>Review alerts manually. Teacher names come from the timetable.</small>
  </section>
}

export default function CameraBoard({api}){
  const [feeds,setFeeds]=useState([])
  const [error,setError]=useState(false)
  useEffect(()=>{
    let stopped=false,timer
    async function poll(){
      let next=[]
      try{
        next=await api('/camera-board')
        if(!Array.isArray(next))throw Error()
        if(!stopped){setFeeds(next);setError(false)}
      }catch{
        if(!stopped)setError(true)
      }
      if(!stopped)timer=setTimeout(poll,next?.length?800:5000)
    }
    poll()
    return ()=>{stopped=true;clearTimeout(timer)}
  },[api])
  return error?<p role="alert">Camera status unavailable · No data</p>:<CameraRows feeds={feeds}/>
}
