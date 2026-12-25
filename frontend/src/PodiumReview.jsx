import {useEffect,useRef,useState} from 'react'
import {signature,recovery,returnView} from './turn.mjs'
import {Icon} from './Shell.jsx'
import {clock} from './track.mjs'
import {fit,unpad,session,observe} from './presence.mjs'
import {podium,shirt,cpRemember,cpSimilarity} from './podium.mjs'
import {W,H,patch,follow,freeze,resumable,searchView,thresholdFor,suspend,pick,exportReview,mapping} from './follow.mjs'

const limit=.45
const pct=x=>x*100+'%'
const rect=([x,y,r,b])=>({left:pct(x),top:pct(y),width:pct(r-x),height:pct(b-y)})
const blank=()=>({...session(),label:'No teacher confirmed',room:'Checking room',zoneCount:0})
const ctx=(w,h)=>{
  const c=document.createElement('canvas')
  c.width=w;c.height=h
  return c.getContext('2d',{willReadFrequently:true})
}
function point(e){
  const b=e.currentTarget.getBoundingClientRect()
  const bound=x=>Math.min(1,Math.max(0,x))
  return [bound((e.clientX-b.left)/b.width),bound((e.clientY-b.top)/b.height)]
}

// The session, file URL, target and CSV are private to this player.
export default function PodiumReview({active}){
  const player=useRef(null),picker=useRef(null),box=useRef(null),source=useRef(null)
  const held=useRef(null),warm=useRef(null),current=useRef(blank()),drag=useRef(null),serial=useRef(0)
  const [stats,show]=useState(current.current),[error,tell]=useState('')
  const [title,name]=useState(''),[frame,layout]=useState(fit(960,540))
  const [duration,length]=useState(0),[now,at]=useState(0),[playing,play]=useState(false)
  const [zone,setZone]=useState(null),[drawing,draw]=useState(''),[draft,preview]=useState(null)
  const [lag,delay]=useState(null),[ended,finish]=useState(false),[waiting,wait]=useState(false)
  const [uncertain,flag]=useState(false)
  const chosen=useRef(null),converting=useRef(null)
  const [dvr,setDvr]=useState(false),[from,setFrom]=useState('0'),[span,setSpan]=useState('60')
  const [working,setWorking]=useState(false),[offset,setOffset]=useState(0)
  const locked=!!stats.target?.lock
  const ready=duration>0
  function update(s){current.current=s;show(s)}
  function hide(){held.current=null;if(box.current)box.current.hidden=true}
  function stop(seek=false){
    serial.current++
    player.current?.pause()
    play(false);wait(false);flag(false)
    if(seek||!current.current.target?.lock)hide()
    update(seek?suspend(current.current,true):freeze(current.current))
  }
  function reset(){
    stop(true);update(blank());tell('');delay(null);finish(false)
    drag.current=null;preview(null);draw('');setZone(null)
  }
  function close(){
    converting.current?.abort();converting.current=null;chosen.current=null
    setDvr(false);setWorking(false);setOffset(0);setFrom("0");setSpan("60")
    reset();name('');length(0);at(0)
    const v=player.current
    v.removeAttribute('src');v.load()
    if(source.current)URL.revokeObjectURL(source.current)
    source.current=null
  }
  async function open(f){
    close()
    if(!f.size){tell('This file is empty.');return}
    chosen.current=f
    name(f.name)
    try{
      const header=new Uint8Array(await f.slice(0,4).arrayBuffer())
      if(chosen.current!==f)return
      if(String.fromCharCode(...header)==='IMKH'){setDvr(true);return}
    }catch{tell('Cannot read the selected file.');return}
    source.current=URL.createObjectURL(f)
    name(f.name);player.current.src=source.current
  }
  async function convert(start=0,seconds=0){
    const file=chosen.current
    if(!file||converting.current)return
    const token=new AbortController()
    converting.current=token;setWorking(true)
    stop(true);length(0);at(0)
    tell('Converting locally. Long recordings take more time.')
    try{
      const r=await fetch('/videos/compatible?preview=true&offset='+start+'&seconds='+seconds+'&size='+file.size,{method:'POST',headers:{'Content-Type':'application/octet-stream'},body:file,signal:token.signal})
      if(!r.ok)throw Error((await r.json().catch(()=>null))?.detail||'Conversion failed. Check the local server.')
      const clip=await r.blob()
      if(token.signal.aborted)return
      chosen.current=null;setOffset(start)
      URL.revokeObjectURL(source.current)
      source.current=URL.createObjectURL(clip)
      tell('')
      player.current.src=source.current
    }catch(e){if(!token.signal.aborted)tell(e.message)}
    finally{if(converting.current===token){converting.current=null;setWorking(false)}}
  }
  useEffect(()=>{
    // Load the local detector once when this tab opens, using a blank frame.
    if(active&&!warm.current){
      const c=ctx(960,540)
      warm.current=new Promise(resolve=>c.canvas.toBlob(resolve,'image/jpeg')).then(body=>
        fetch('/pilot/detect?mode=people&threshold=25',{method:'POST',body,
          headers:{'X-ClassPulse':'preview','Content-Type':'image/jpeg'}})
      ).then(r=>r.arrayBuffer()).catch(()=>{})
    }
  },[active])
  useEffect(()=>()=>{
    converting.current?.abort()
    if(source.current)URL.revokeObjectURL(source.current)
  },[])
  useEffect(()=>{
    if(!active&&playing)stop()
  },[active,playing])

  useEffect(()=>{
    function hidden(){if(document.hidden&&playing)stop()}
    document.addEventListener('visibilitychange',hidden)
    return ()=>document.removeEventListener('visibilitychange',hidden)
  },[playing])

  function seek(t){
    stop(true);finish(false);player.current.currentTime=t;at(t)
  }
  function start(){
    if(playing){stop();return}
    if(ended){seek(0)}
    tell('');draw('');finish(false);wait(true);play(true)
  }
  function choose(){
    const s=current.current
    if(!s.ready||!s.target||s.target.id!==stats.target?.id||Math.abs(player.current.currentTime-s.time)>.45)return
    update({...s,ready:false,target:{...s.target,lock:true},label:'Teacher selected'})
  }
  function release(){
    stop(true)
    const s=current.current
    draw('');preview(null);drag.current=null
    update({...s,target:null,label:'No teacher confirmed'})
  }

  useEffect(()=>{
    if(!active||!playing)return
    const id=serial.current,job=new AbortController(),v=player.current
    const detector=ctx(960,540),small=ctx(W,H),ref=ctx(W,H)
    const valid=()=>!job.signal.aborted&&serial.current===id
    const history=[]
    let busy=false,lastSample=-10,lastPaint=-10,pending,alarm,motion=null
    let retries=0,starting=true,buffering=false
    function markLost(lost){
      if(lost!==buffering){buffering=lost;flag(lost)}
    }
    function paint(b,confirmed,checking=false){
      if(motion?.blocked||!b||!box.current){hide();return}
      if(confirmed&&!checking&&current.current.target?.anchor?.length===375){
        const a=current.current.target.anchor
        const v2=shirt(small,{x:0,y:0,width:W,height:H},b)
        if(!v.paused&&cpSimilarity(current.current.target,v2)<.73){
          if(motion){motion.tentative=true;motion.visual=null}
          markLost(true);hide();return
        }
      }
      const el=box.current
      el.className='bbox '+(confirmed&&!checking?'confirmed':'candidate')
      Object.assign(el.style,rect(b))
      el.firstChild.textContent=checking?'Checking match':confirmed?'Teacher':'Candidate'
      el.firstChild.style.left=b[0]>.78?'auto':'0'
      el.firstChild.style.right=b[0]>.78?'0':'auto'
      el.hidden=false
      if(current.current.target?.lock&&motion)held.current={id:current.current.target.id,b,at:v.currentTime,last:motion.time}
    }
    function pixels(canvas,src){
      canvas.drawImage(src,0,0,W,H)
      return canvas.getImageData(0,0,W,H).data
    }
    // Keep a verified visual patch moving during missed detector samples.
    // This is an amber preview only, never a source of attendance time.
    function visibleAt(t){
      return motion?.confirmed&&motion.visual&&
        (t-motion.time<1.45||(t-motion.time<10&&t-motion.verified<.20))
    }
    function recheck(){
      if(visibleAt(v.currentTime)){
        motion.tentative=true
        paint(motion.visual,false,true)
      }else{hide();motion=null}
      markLost(true)
      update(suspend(current.current))
    }
    // Only one model request at a time. Drop stale results instead of queueing frames.
    async function measure(t){
      busy=true;lastSample=t
      const started=performance.now()
      try{
        const target=current.current.target
        const prior=target?.lock&&visibleAt(t)?motion.visual:null
        const searching=target?.lock&&target.signature&&(target.recheck||t-target.last>.65)
        const view=searching?returnView(target,t):target?.justReturned?returnView({returning:{...target,time:t,n:1}},t):searchView(target,zone,prior)
        const minScore=thresholdFor(target,prior)
        const [x,y,w,h]=view,transform=mapping(view)
        ref.drawImage(v,0,0,W,H)
        const sample=ref.getImageData(0,0,W,H).data
        while(history.length&&t-history[0].time>.72)history.shift()
        const previous=history.length&&t-history[0].time>.22?history[0].image:null
        history.push({time:t,image:sample})
        detector.drawImage(v,x*v.videoWidth,y*v.videoHeight,w*v.videoWidth,h*v.videoHeight,0,0,960,540)
        const blob=await new Promise(resolve=>detector.canvas.toBlob(resolve,'image/jpeg',.90))
        if(!valid())return
        if(!blob)throw Error('Frame unavailable.')
        const r=await fetch('/pilot/detect?mode=people&threshold='+Math.round(100*minScore),{
          method:'POST',body:blob,signal:job.signal,headers:{'X-ClassPulse':'preview','Content-Type':'image/jpeg'}})
        if(!valid())return
        if(r.status===429){
          if(starting){if(++retries>8)throw Error('Detector busy. Try again in a moment.');alarm=setTimeout(()=>{if(valid())measure(v.currentTime)},300)}
          return
        }
        if(!r.ok)throw Error([401,403].includes(r.status)?'Sign in as admin to review recordings.':'Detector unavailable. Check the local server.')
        const result=await r.json()
        if(target?.lock!==current.current.target?.lock)return
        if(!valid())return
        if(!result.model)throw Error('Restart ClassPulse to load the detector.')
        delay(Math.round(performance.now()-started))
        const elapsed=v.currentTime-t
        if(elapsed>1.25){recheck();return}
        const boxes=unpad(result.boxes,transform),s=current.current
        const region=zone||[-1,-1,-1,-1]
        const look=b=>shirt(ref,{x:0,y:0,width:W,height:H},b)
        const back=searching?recovery(target,boxes,t,look,sample,previous):null
        const evidence=podium(s,boxes.filter(b=>b[4]>=(s.target?.lock ? minScore : limit)),region,t,look,boxes.length>0,prior,back)
        if(target?.lock&&target.signature&&target.n<=5&&!target.recheck&&evidence.tracks.length&&
           !searching&&t-target.start<1.3&&!target.views?.length){
          const refined=evidence.target.b
          if(refined[4]>.65&&Math.abs(evidence.target.x-target.x)<.05){
            evidence.target.views=[{anchor:look(refined),signature:signature(sample,refined)}]
          }
        }
        if(evidence.target?.lock&&!evidence.target.signature&&evidence.tracks.length)
          evidence.target.signature=signature(sample,evidence.target.b)
        if(w<1||h<1)evidence.room=boxes.length?'Person in view':'No person detected in this area'
        const next=observe(s,boxes,region,limit,t,evidence)
        update(next);markLost(!!next.target?.lock&&!next.confirmed)
        if(searching&&!next.confirmed){motion=null;hide();markLost(true)}
        if(evidence.ambiguous){
          // Hold the independent motion hypothesis privately. Never show
          // an ambiguous match or let either candidate update the template.
          if(motion&&prior){motion.tentative=true;motion.blocked=true}
          else motion=null
          hide();markLost(true)
        }
        const track=next.tracks[0]
        if(evidence.ambiguous){ /* wait for consecutive matches */ }else if(elapsed>.5){
          // Never jump to an old position. Keep only the current visual match
          // and use it to aim the next request. Delay is not presence.
          if(!next.confirmed||!motion?.visual||!prior||evidence.ambiguous){recheck();return}
          motion.tentative=true
          markLost(true)
          paint(motion.visual,false,true)
        }else if(track){
          const p=patch(ref.getImageData(0,0,W,H).data,track.box)
          const age=Math.max(0,v.currentTime-t)
          // Compensate for movement since this detector image was captured.
          if(!searching&&prior&&motion?.visual){
            p.dx=Math.round((motion.visual[0]-prior[0])*W)
            p.dy=Math.round((motion.visual[1]-prior[1])*H)
          }
          const visual=v.paused?track.box:follow(p,pixels(small,v),Math.min(19,7+Math.round(age*36)))
          if(visual&&(!next.confirmed||v.paused||p.error<=28)){
            motion={p,time:t,verified:t,confirmed:!!next.confirmed,visual}
            paint(visual,motion.confirmed)
          }else{
            if(!motion?.visual){motion={p,time:t,confirmed:!!next.confirmed};hide()}
            else if(motion.confirmed&&next.confirmed){
              motion.tentative=true
              paint(motion.visual,false,true)
            }
            markLost(true)
          }
        }else if(visibleAt(t)&&!evidence.ambiguous){
          // Show only a tentative visual match, never fill missing attendance.
          motion.tentative=true
          paint(motion.visual,false,true)
        }else{motion=null;hide()}
        clearTimeout(alarm)
        alarm=setTimeout(()=>{if(valid())recheck()},650)
        if(starting){
          starting=false;wait(false)
          await v.play()
        }
      }catch(e){if(valid()){stop(true);tell(e.message)}}
      finally{busy=false}
    }
    // Independently follow the selected patch on each decoded frame.
    const native=typeof v.requestVideoFrameCallback==='function'
    let onVideo=false
    function queue(){onVideo=native;pending=native?v.requestVideoFrameCallback(tick):requestAnimationFrame(tick)}
    function tick(_,meta){
      if(!valid())return
      queue()
      const t=meta?.mediaTime??v.currentTime
      if(starting||v.paused||v.seeking||v.readyState<2||t===lastPaint)return
      lastPaint=t
      if(motion&&motion.confirmed&&t-motion.time>.50)motion.tentative=true
      if(motion&&(visibleAt(t)||t-motion.time<=(motion.tentative?1.45:.55))){
        const image=pixels(small,v)
        const visual=follow(motion.p,image,7)
        // Refresh between detector checks only on strong, unambiguous matches.
        if(visual&&motion.confirmed&&motion.p.error<18&&t-motion.time>.35){
          const a=current.current.target?.anchor
          if(a?.length===375){
            const nowLook=shirt(small,{x:0,y:0,width:W,height:H},visual)
            if(cpSimilarity(current.current.target,nowLook)>.86)motion.verified=t
          }
        }
        if(visual&&motion.p.error>24)motion.tentative=true
        if(!motion.blocked&&visual&&motion.p.error<(motion.tentative?16:25)&&(t-motion.time<1.1||motion.verified===t)){
          motion.p=patch(image,visual)
        }
        motion.visual=visual
        
        paint(visual,motion.confirmed,motion.tentative)
        markLost(!visual||!!motion.tentative||!!motion.blocked)
      }else if(motion){motion=null;hide();markLost(true)}
      if(!busy&&t-lastSample>=.095)measure(t)
    }
    function prime(){
      if(!valid())return
      if(v.seeking||v.readyState<2){pending=requestAnimationFrame(prime);return}
      const snap=held.current
      if(resumable(snap,current.current.target,v.currentTime)){
        motion={p:patch(pixels(small,v),snap.b),time:snap.last,verified:v.currentTime,visual:snap.b,confirmed:true,tentative:true}
      }
      queue();measure(v.currentTime)
    }
    Promise.resolve(warm.current).then(prime)
    return ()=>{
      job.abort();clearTimeout(alarm)
      if(onVideo)v.cancelVideoFrameCallback(pending)
      else if(pending!=null)cancelAnimationFrame(pending)
    }
  },[active,playing,zone,frame])

  function toggle(kind){
    tell('');drag.current=null;preview(null);hide()
    draw(drawing===kind?'':kind)
  }
  function move(e,end){
    if(!drag.current||!drawing)return
    const [x,y]=drag.current,[r,b]=point(e)
    const z=[Math.min(x,r),Math.min(y,b),Math.max(x,r),Math.max(y,b)]
    if(!end){preview(z);return}
    drag.current=null;preview(null)
    if(z[2]-z[0]<.015||z[3]-z[1]<(drawing!=='zone'?.065:.03)){
      tell('Draw a larger box.');return
    }
    if(drawing==='person'||drawing==='angle'){
      const v=player.current
      if(v.seeking||v.readyState<2){tell('Wait for the frame, then draw again.');return}
      const c=ctx(W,H)
      c.drawImage(v,0,0,W,H)
      const selected=pick(current.current,z,shirt(c,{x:0,y:0,width:W,height:H},z),v.currentTime)
      selected.target.initialHeight=selected.target.h;selected.target.signature=signature(c.getImageData(0,0,W,H).data,z)
      if(drawing==='angle'&&current.current.target?.lock){
        const old=current.current.target
        cpRemember(old,selected.target)
        selected.target.id=old.id
        selected.next=current.current.next
      }
      update(selected)
      held.current={id:current.current.target.id,b:z,at:v.currentTime,last:v.currentTime}
      const el=box.current
      el.className='bbox confirmed' ;Object.assign(el.style,rect(z));el.firstChild.textContent='Selected';el.hidden=false
    }else setZone(z)
    draw('');tell('')
  }
  function download(){
    const a=document.createElement('a')
    a.href=URL.createObjectURL(new Blob([exportReview(stats,zone||['','','',''])],{type:'text/csv'}))
    a.download='ClassPulse-Podium.csv';a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }
  const tracked=!!stats.confirmed&&!uncertain
  const status=waiting?'Loading detector':ended?'Review ended':!playing?locked?(stats.label==='Paused'?'Paused · selection saved':'Teacher selected'):stats.samples?'Paused':ready?'Ready':'Select video':
    uncertain?(stats.target?.returning?'Checking return':'Rechecking'):stats.label
  const guidance=drawing==='angle'?'Draw around the same teacher in this new view.':drawing==='person'?'Drag around the teacher from head to feet.':
    drawing?'Drag around the floor at the podium. Exclude the seats.':
    dvr&&!ready?'Choose a short segment first. Full conversion can take several GB.':!ready?'Open a video. Unsupported playback formats are converted on the local server.':
    locked?'Selection lock active. Amber means rechecking.':
    zone?'Start playback. Confirm the highlighted person only if they are the teacher.':
    'Draw the podium area or select the teacher directly.'
  return <div className="studio" aria-label="Recorded podium review">
    <div className="monitor-grid">
      <section className="feed">
        <div className="tools">
          <b title={title}>{title||'Podium Review'}</b>
          <input type="file" accept="video/*,.avi,.mp4,.mov,.mkv,.webm,.wmv,.m4v,.ts,.mts,.m2ts,.mpg,.mpeg,.flv,.3gp,.ogv" ref={picker} hidden onChange={e=>{
            const f=e.target.files[0];if(f)open(f);e.target.value=''
          }}/>
          <button onClick={()=>picker.current.click()}><Icon name="Recordings"/>Open recording</button>
          {title&&<button className="pale" onClick={close} aria-label="Close recording"><Icon name="close"/></button>}
        </div>
        {dvr&&!ready&&<div className="tools">
          <label>Start (sec) <input type="number" step="1" min="0" max="604800" style={{width:90}} value={from} disabled={working} onChange={e=>setFrom(e.target.value)}/></label>
          <select value={span} disabled={working} onChange={e=>setSpan(e.target.value)} aria-label="Preview length">
           <option value="60">1 minute</option><option value="300">5 minutes</option><option value="900">15 minutes</option>
          </select>
          <button disabled={working||from===''||!Number.isInteger(+from)||+from<0||+from>604800} onClick={()=>convert(+from,+span)}>{working?'Converting...':'Open segment'}</button>
        </div>}
        {dvr&&ready&&<small>Silent CCTV preview from {clock(offset)}. Playback time and CSV are relative to this segment.</small>}
        <div className="screen">
          <div className={'media'+(drawing?' drawing':'')} style={rect([frame.x/960,frame.y/540,(frame.x+frame.width)/960,(frame.y+frame.height)/540])}
            onPointerDown={e=>{if(drawing&&e.isPrimary){e.currentTarget.setPointerCapture(e.pointerId);drag.current=point(e)}}}
            onPointerMove={e=>move(e,false)} onPointerUp={e=>move(e,true)}
            onPointerCancel={()=>{drag.current=null;preview(null)}}>
            <video muted playsInline ref={player}
              onLoadedData={e=>{
                const v=e.currentTarget
                if(!source.current||v.currentSrc!==source.current||!v.videoWidth)return
                layout(fit(v.videoWidth,v.videoHeight))
                if(!Number.isFinite(v.duration)||!v.duration){if(chosen.current)convert();else tell('Video duration unavailable.')}
                else length(v.duration)
              }}
              onTimeUpdate={e=>at(e.currentTarget.currentTime)}
              onEnded={()=>{stop(true);finish(true)}}
              onError={()=>{if(source.current&&player.current?.error){if(chosen.current&&!duration)convert();else{stop(true);tell('Playback failed. Try a standard H.264 MP4.')}}}}/>
            {zone&&<div className="zone" style={rect(zone)}><span>Podium</span></div>}
            {draft&&<div className="zone" style={rect(draft)}/>}
            <div ref={box} className="bbox" hidden><span/></div>
          </div>
          {!ready&&<div className="empty"><div className="focus-mark"><Icon name="Recordings"/></div>
            <strong>{working?'Converting locally':error?'Check recording':dvr?'Select a CCTV segment':title?'Preparing video':'Open a recorded video'}</strong></div>}
          {ready&&<div className="live-chip">{playing?'PLAYBACK':'RECORDING'} · {clock(now)}</div>}
        </div>
        {ready&&<div className="seek"><small>{clock(now)}</small><input aria-label="Seek recording" type="range" value={now} max={duration} step=".1" onChange={e=>seek(+e.target.value)}/><small>{clock(duration)}</small></div>}
        <div className="tools bottom">
          <button disabled={!ready||(!zone&&!locked)||!!drawing} onClick={start}>{playing?'Pause':ended?'Replay':stats.samples?'Resume':'Start playback'}</button>
          <button className="pale" disabled={!ready||playing||locked} onClick={()=>toggle('zone')}>{drawing==='zone'?'Cancel':zone?'Redraw podium':'Draw podium'}</button>
          <button className="pale" disabled={!ready||playing||(locked&&drawing!=='person')} onClick={()=>toggle('person')}>{drawing==='person'?'Cancel':'Select teacher'}</button>
        </div>
        <small className="mode-note">{guidance}</small>
        {error&&<p role="alert">{error}</p>}
      </section>
      <section className="controls">
        <div className="tools"><h2>Tracking</h2><span role="status" className={'signal '+(tracked?'present':playing?'checking':'idle')}>{status}</span></div>
        <div className="timing">
          <small>Tracked time</small>
          <strong>{clock(stats.seconds)}</strong>
          <div className="counts">
            <div><b>{zone?stats.zoneCount:locked?1:0}</b>{zone?'At podium':'Selected'}</div>
            <div><b>{stats.samples}</b>Checks</div>
            <div><b>{lag===null?'—':lag+' ms'}</b>Last check</div>
          </div>
        </div>
        {playing&&stats.ready&&!uncertain&&<button onClick={choose}>Confirm teacher</button>}
        {locked&&(!drawing||drawing==='angle')&&<button onClick={()=>{if(playing)stop();toggle('angle')}}>{drawing==='angle'?'Cancel':'Add teacher view'}</button>}
        {locked&&!drawing&&<button className="pale" onClick={release}>Release teacher</button>}
        {locked&&!drawing&&<button className="pale" style={{marginLeft:6}} onClick={()=>{stop(true);toggle('person')}}>Re-select</button>}
        {playing&&<small className="mode-note">{uncertain?'Checking room':stats.room}</small>}
        {playing&&locked&&!tracked&&<small className="mode-note">Searching for the same teacher. If missed, use Add teacher view.</small>}
        {!playing&&stats.samples>0&&<small className="mode-note">{stats.seconds>0?'Only confirmed intervals are counted.':'No confirmed teacher time.'}</small>}
        <div style={{borderTop:'1px solid #dbe5ea',paddingTop:16,marginTop:16}}>
          <button className="pale" disabled={!stats.samples} onClick={download}><Icon name="download"/>Export review CSV</button>
          <small className="hint">Tracking · {locked?'Saved views · '+(stats.target.manual?.length||1):'No teacher selected'}</small>
        </div>
      </section>
    </div>
  </div>
}

