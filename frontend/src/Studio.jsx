import {useEffect,useRef,useState} from 'react'
import {Icon} from './Shell.jsx'
import {step,empty,clock} from './track.mjs'
import {session,interrupt,observe,fit,unpad} from './presence.mjs'
import {detectors,monitorUrl,sourcePoint,viewBox} from './monitor-view.mjs'
import './studio.css'

const full=[0,0,1,1]
const pct=n=>Math.round(n*100)+'%'
const rect=([x,y,r,b])=>({left:pctFine(x),top:pctFine(y),width:pctFine(r-x),height:pctFine(b-y)})
const pctFine=n=>n*100+'%'
const stopStream=s=>s?.getTracks().forEach(t=>t.stop())
const position=e=>{
  const b=e.currentTarget.getBoundingClientRect(),clip=n=>Math.min(1,Math.max(0,n))
  return [clip((e.clientX-b.left)/b.width),clip((e.clientY-b.top)/b.height)]
}

export default function Studio(){
  const video=useRef(null),file=useRef(null),source=useRef(null),epoch=useRef(0),drag=useRef(null)
  const state=useRef(session())
  const [stats,show]=useState(state.current),[obs,display]=useState(null)
  const [title,name]=useState(''),[ready,setReady]=useState(false),[running,run]=useState(false)
  const [msg,tell]=useState(''),[single,once]=useState(false),[pending,wait]=useState(false)
  const [zone,setZone]=useState(full),[draft,setDraft]=useState(null),[draw,drawing]=useState(false)
  const [cut,setCut]=useState(.25),[duration,length]=useState(0),[now,at]=useState(0)
  const [frame,layout]=useState(fit(960,540)),[ended,finish]=useState(false)
  const [mirror,setMirror]=useState(true)
  const [mode,setMode]=useState('exam')
  const [camera,isCamera]=useState(false),[delayed,delay]=useState(false)
  const flipped=camera&&mirror
  const displayBox=box=>viewBox(box,flipped)
  const pointer=e=>sourcePoint(position(e),flipped)
  function chooseMode(value){
    reset();setMode(value);setCut(detectors[value].limit)
  }
  function update(value){state.current=value;show(value)}
  function reset(){
    update(session());display(null);tell('');once(false);wait(false);delay(false)
  }
  function release(){
    epoch.current++
    const s=source.current
    source.current=null
    if(typeof s==='string')URL.revokeObjectURL(s)
    else stopStream(s)
  }
  useEffect(()=>()=>release(),[])
  function close(){
    release();run(false);setReady(false);reset();name('');length(0);at(0);setZone(full)
    drawing(false);drag.current=null;setDraft(null);isCamera(false);finish(false);layout(fit(960,540))
    const v=video.current
    v.pause();v.srcObject=null;v.removeAttribute('src');v.load()
  }
  async function open(f){
    close()
    chooseMode(f?'exam':'people')
    const id=epoch.current,v=video.current
    try{
      if(f){
        source.current=URL.createObjectURL(f);v.src=source.current;name(f.name)
      }else{
        name('Webcam');isCamera(true)
        const s=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'user'},width:{ideal:1280},height:{ideal:720}},audio:false})
        if(id!==epoch.current){stopStream(s);return}
        source.current=s
        s.getVideoTracks()[0].onended=()=>{
          if(epoch.current===id){close();tell('Camera disconnected.')}
        }
        v.srcObject=s
        await v.play()
      }
    }catch{
      if(epoch.current===id){close();tell(f?'Cannot open video.':'Camera unavailable. Check permissions.')}
    }
  }
  function pause(){
    run(false);once(false);wait(false);delay(false);display(null);update(interrupt(state.current))
    if(!video.current.srcObject)video.current.pause()
  }
  async function start(){
    if(running){pause();return}
    const id=epoch.current
    tell('');drawing(false);once(false);display(null);finish(false)
    try{
      if(video.current.ended)video.current.currentTime=0
      // Hold the first video frame until the local model is ready.
      if(video.current.srcObject)await video.current.play()
      if(epoch.current===id)run(true)
    }catch{if(epoch.current===id)tell('Playback unavailable. Try an H.264 MP4.')}
  }
  function seek(t){
    pause();finish(false);video.current.currentTime=t;at(t)
  }
  useEffect(()=>{
    if(!ready||(!running&&!single))return
    const v=video.current,c=document.createElement('canvas'),abort=new AbortController()
    const id=epoch.current
    const cancelled=()=>abort.signal.aborted||id!==epoch.current
    c.width=960;c.height=540
    const ctx=c.getContext('2d')
    let timer,expiry,retaken=false
    async function sample(){
      if(cancelled())return
      const time=v.currentTime
      if(v.readyState<2||v.seeking||(running&&time===state.current.time)){
        timer=setTimeout(sample,120);return
      }
      try{
        wait(true)
        ctx.fillStyle='#727272';ctx.fillRect(0,0,960,540)
        ctx.drawImage(v,frame.x,frame.y,frame.width,frame.height)
        const blob=await new Promise(resolve=>c.toBlob(resolve,'image/jpeg',.92))
        if(cancelled())return
        if(!blob)throw Error('Frame unavailable.')
        const r=await fetch(monitorUrl(mode,cut),{method:'POST',body:blob,signal:abort.signal,
          headers:{'X-ClassPulse':'preview','Content-Type':'image/jpeg'}})
        if(cancelled())return
        if(r.status===429){if(single)throw Error('Detector busy. Try again.');timer=setTimeout(sample,350);return}
        if(!r.ok)throw Error(r.status===401?'Sign in again.':'Detector unavailable. Check the server.')
        const res=await r.json()
        if(cancelled())return
        if(!res.model)throw Error('Restart ClassPulse to load the new detector.')
        const boxes=unpad(res.boxes,frame)
        wait(false)
        if(!running){
          if(v.srcObject && v.currentTime-time>1.5 && !retaken){
            retaken=true
            timer=setTimeout(sample,30)
            return
          }
          display({...step(empty(),boxes,zone,cut,time),device:res.device,ms:res.ms})
          once(false);return
        }
        if(!v.srcObject && v.paused){
          await v.play()
          if(cancelled())return
        }
        clearTimeout(expiry)
        if(v.currentTime-time>1.5){
          update(interrupt(state.current));display(null);delay(true)
        }else{
          const next=observe(state.current,boxes,zone,cut,time)
          update(next);display({...next,device:res.device,ms:res.ms});delay(false)
        }
        expiry=setTimeout(()=>{
          if(!cancelled()){display(null);update(interrupt(state.current));delay(true)}
        },1500)
        timer=setTimeout(sample,Math.max(45,135-res.ms))
      }catch(e){if(!cancelled()){pause();tell(e.message)}}
    }
    sample()
    return ()=>{abort.abort();clearTimeout(timer);clearTimeout(expiry)}
  },[running,ready,zone,cut,single,frame,mode])
  // A single webcam check cannot leave a stale box on the moving feed.
  useEffect(()=>{
    if(camera && obs && !running){
      const timer=setTimeout(()=>display(null),1200)
      return ()=>clearTimeout(timer)
    }
  },[camera,obs,running])
  function move(e,done){
    if(!drag.current||!draw)return
    const [a,b]=drag.current,[c,d]=pointer(e)
    const z=[Math.min(a,c),Math.min(b,d),Math.max(a,c),Math.max(b,d)]
    if(!done){setDraft(z);return}
    drag.current=null;setDraft(null)
    if(z[2]-z[0]<.03||z[3]-z[1]<.03){tell('Draw a larger zone.');return}
    reset();setZone(z);drawing(false)
  }
  function download(){
    const rows=['video_seconds,track,confidence,threshold,mode,zone_left,zone_top,zone_right,zone_bottom,presence_seconds_at_event,status',
      ...[...stats.events].reverse().map(t=>[t.time.toFixed(2),t.id,t.score,cut,mode,...zone,t.seconds.toFixed(2),'review'].join(','))]
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([rows.join('\r\n')],{type:'text/csv'}))
    a.download='ClassPulse-monitoring.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  const inside=obs?.tracks.filter(t=>t.inside).length||0
  const status=msg?'Check source':!ready?title?'Connecting':'Offline':ended?'Ended':
    !running?single?'Checking':obs?'Frame preview':stats.samples?'Paused':'Ready':
    delayed?'Waiting for signal':!obs?'Starting':stats.confirmed?'Presence detected':inside?'Checking':'No detection'
  const tone=running&&stats.confirmed?'present':running&&inside?'checking':'idle'
  return <div className="studio">
    <div className="monitor-grid">
      <section className="feed">
        <div className="tools">
          <b title={title}>{title||'Video source'}</b>
          <input type="file" accept="video/*" hidden ref={file} onChange={e=>{
            const f=e.target.files[0];if(f)open(f);e.target.value=''
          }}/>
          <button onClick={()=>file.current.click()}><Icon name="Recordings"/>Open video</button>
          <button className="pale" onClick={()=>open()}><Icon name="Studio"/>Webcam</button>
          {title&&<button className="pale" onClick={close} aria-label="Close source"><Icon name="close"/></button>}
        </div>
        {!title&&<small className="file-hint">H.264 MP4 or WebM · Select Recordings for full reports.</small>}
        <div className="screen">
          <div className={'media'+(draw?' drawing':'')} style={rect([frame.x/960,frame.y/540,(frame.x+frame.width)/960,(frame.y+frame.height)/540])}
            onPointerDown={e=>{if(draw){e.currentTarget.setPointerCapture(e.pointerId);drag.current=pointer(e)}}}
            onPointerMove={e=>move(e,false)} onPointerUp={e=>move(e,true)}
            onPointerCancel={()=>{drag.current=null;setDraft(null)}}>
            <video muted playsInline ref={video} className={flipped?'selfie':''}
              onLoadedData={e=>{
                const v=e.currentTarget
                if(!source.current||!v.videoWidth)return
                layout(fit(v.videoWidth,v.videoHeight));setReady(true)
                length(Number.isFinite(v.duration)?v.duration:0)
              }}
              onTimeUpdate={e=>at(e.currentTarget.currentTime)}
              onEnded={()=>{pause();finish(true)}}
              onError={()=>{if(source.current){close();tell('Cannot play this video. Try an H.264 MP4.')}}}/>
            {ready&&(zone!==full||draw)&&<div className="zone" style={rect(displayBox(draft||zone))}><span>{draw?'Drag to set zone':'Zone'}</span></div>}
            {obs?.tracks.map(t=><div key={t.id} className={'bbox '+(t.hits>=3?'confirmed':t.inside?'candidate':'outside')} style={rect(displayBox(t.box))}>
              <span style={displayBox(t.box)[0]>.77?{right:0,left:'auto'}:{}}>#{t.id} · {pct(t.box[4])}</span>
            </div>)}
          </div>
          {!ready&&<div className="empty"><div className="focus-mark"><Icon name="Studio"/></div><strong>{title?'Preparing source…':'Open a video or use your webcam'}</strong></div>}
          {running&&<div className="live-chip">{camera?'LIVE':'PLAYBACK'} · {clock(now)}</div>}
        </div>
        {duration>0&&<div className="seek"><small>{clock(now)}</small><input aria-label="Seek video" type="range" value={now} max={duration} step=".1" onChange={e=>seek(+e.target.value)}/><small>{clock(duration)}</small></div>}
        <div className="tools bottom">
          <button disabled={!ready||single} onClick={start}>{running?'Pause':ended?'Replay':stats.samples?'Resume':'Start monitoring'}</button>
          <button className="pale" disabled={!ready||running||pending} onClick={()=>{tell('');drawing(false);once(true)}}>Check frame</button>
          {camera&&<button type="button" className="pale mirror-control" aria-pressed={mirror}
            onClick={()=>{drag.current=null;setDraft(null);setMirror(x=>!x)}}>Mirror {mirror?'on':'off'}</button>}
          <small>{draw?'Drag to select a zone':camera?'Camera on':obs?obs.device+' · '+obs.ms+' ms':''}</small>
        </div>
        {msg&&<p role="alert">{msg}</p>}
      </section>
      <section className="controls">
        <div className="tools"><h2>Presence</h2><span role="status" className={'signal '+tone}>{status}</span></div>
        <div className="timing">
          <small>Detected time</small>
          <strong aria-label="Detected time">{clock(stats.seconds)}</strong>
          <div className="counts"><div><b>{inside}</b>In zone</div><div><b>{stats.confirmed}</b>Confirmed</div><div><b>{stats.samples}</b>Samples</div></div>
        </div>
        <label className="detector-mode">Detect
          <select value={mode} disabled={!ready||running||pending} onChange={e=>chooseMode(e.target.value)}>
            {Object.entries(detectors).map(([key,option])=><option key={key} value={key}>{option.title}</option>)}
          </select>
        </label>
        <small className="mode-note">{detectors[mode].note}</small>
        <label className="threshold">Confidence <b>{pct(cut)}</b>
          <input type="range" min=".05" max=".95" step=".05" value={cut} disabled={running||pending} onChange={e=>{reset();setCut(+e.target.value)}}/>
        </label>
        <div className="tools">
          <button className="pale" disabled={!ready||running||pending} onClick={()=>{tell('');drawing(!draw)}}>{draw?'Cancel':'Draw zone'}</button>
          <button className="pale" disabled={!ready||running||pending} onClick={()=>{reset();drawing(false);setZone(full)}}>Reset</button>
        </div>
        <small className="hint">3 matches confirm a track. Changing detection settings resets time.</small>
      </section>
    </div>
    <section className="activity-monitor">
      <div className="tools"><b>Detection log · {stats.count}</b>
        <button className="pale" disabled={!stats.count} onClick={download}><Icon name="download"/>Export CSV</button>
      </div>
      {!stats.count?<p>No confirmed tracks yet.</p>:
        <div className="entries">{stats.events.slice(0,100).map(t=><div className="log-row" key={t.id}>
          <strong>{clock(t.time)}</strong><span>Track #{t.id}</span><span>{pct(t.score)} confidence</span>
          {duration>0&&<button className="pale" onClick={()=>seek(t.time)}>Inspect</button>}
        </div>)}</div>}
      <small>{stats.count>100?'Latest 100 shown. ':''}Estimated presence only. Attendance is unchanged.</small>
    </section>
  </div>
}

