import {useState,useEffect,useRef} from 'react'
import './precision.css'
const headers={'Content-Type':'application/json','X-ClassPulse':'precision'}
async function get(url,opt={}){
 const r=await fetch('/precision/'+url,{cache:'no-store',...opt})
 if(!r.ok){const m=await r.json().catch(()=>({}));throw Error(typeof m.detail==='string'?m.detail:'Check your selection and login.')}
 return r
}
export default function Precision({video,disabled,onBusy,clip}){
 const [start,S]=useState(String(clip.start)),[len,L]=useState(String(clip.len)),[pos,P]=useState(String(clip.pos)),[image,I]=useState(null),[marks,M]=useState([]),[draft,D]=useState(null),[job,J]=useState(''),[info,F]=useState({}),[error,E]=useState(''),[loading,B]=useState(false)
 const drag=useRef(null),active=info.state==='running',busy=active||loading||disabled
 useEffect(()=>{onBusy?.(active||loading)},[active,loading,onBusy])
 useEffect(()=>()=>{if(image)URL.revokeObjectURL(image.src)},[image])
 useEffect(()=>{
  if(!job||!active)return
  let gone=false,timer
  async function poll(){
   try{const d=await (await get('jobs/'+job)).json();if(!gone){F(d);E(d.error||'')}}catch(e){if(!gone)E(e.message)}
   if(!gone)timer=setTimeout(poll,1100)
  }
  poll();return()=>{gone=true;clearTimeout(timer)}
 },[job,active])
 async function load(){
  if(!start||!len||!pos||+start<0||+len<1||+len>60||+pos<0||+pos>=+len){E('Choose a time inside a 1–60 second clip.');return}
  B(true);E('');I(null);D(null)
  try{
   const r=await get(video+'/frame?at='+(+start + +pos))
   const at=Number(r.headers.get('X-Time'))
   if(at>=+start + +len)throw Error('Choose an earlier frame.')
   I({src:URL.createObjectURL(await r.blob()),at})
  }catch(e){E(e.message)}finally{B(false)}
 }
 function point(e){
  const r=e.currentTarget.getBoundingClientRect(),c=v=>Math.min(1,Math.max(0,v))
  return [c((e.clientX-r.left)/r.width),c((e.clientY-r.top)/r.height)]
 }
 function draw(e,end){
  if(!drag.current||busy)return
  const [x,y]=drag.current,[a,b]=point(e),box=[Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)]
  if(!end){D(box);return}
  drag.current=null;D(null)
  if(box[2]-box[0]<.012||box[3]-box[1]<.04){E('Draw a larger box.');return}
  const list=marks.filter(m=>Math.abs(m.at-image.at)>.001)
  if(list.length>=8){E('Remove a selection first.');return}
  M([...list,{at:image.at,box}].sort((a,b)=>a.at-b.at));E('')
 }
 async function run(){
  B(true);E('')
  try{
   const r=await get(video+'/run',{method:'POST',headers,body:JSON.stringify({start:+start,length:+len,marks,prior:job||null})})
   J((await r.json()).id);F({state:'running',stage:'Starting',progress:0})
  }catch(e){E(e.message)}finally{B(false)}
 }
 const box=draft||marks.find(m=>m.at===image?.at)?.box
 const url='/precision/jobs/'+job+'/'
 function reset(){I(null);M([]);F({});J('');P('0');E('')}
 return <section className="prec"><h2>Precision Analysis</h2>
 <p>Optional · Track a person for up to 60 seconds. Show a frame and draw a box.</p>
 <fieldset disabled={busy}><div className="prRow">
 <label>Start (s)<input type="number" min="0" value={start} onChange={e=>{reset();S(e.target.value)}}/></label>
 <label>Length (1–60 s)<input type="number" min="1" max="60" value={len} onChange={e=>{reset();L(e.target.value)}}/></label>
 <label>Time in clip (s)<input type="number" min="0" step=".1" value={pos} onChange={e=>{P(e.target.value);I(null)}}/></label>
 <button type="button" onClick={load}>{loading?'Please wait…':'Show frame'}</button></div>
 {image&&<><p>Drag a box around the person. Change the clip time to add another view.</p>
 <div className="prImage" onPointerDown={e=>{if(e.isPrimary&&!busy){drag.current=point(e);e.currentTarget.setPointerCapture(e.pointerId)}}} onPointerMove={e=>draw(e,false)} onPointerUp={e=>draw(e,true)} onPointerCancel={()=>{drag.current=null;D(null)}}>
 <img alt="Recording frame" draggable={false} src={image.src}/>{box&&<span style={{left:box[0]*100+'%',top:box[1]*100+'%',width:(box[2]-box[0])*100+'%',height:(box[3]-box[1])*100+'%'}}/>}</div></>}
 <div className="prRow">{marks.map(m=><button type="button" key={m.at} title="Remove view" onClick={()=>M(marks.filter(x=>x!==m))}>{(m.at-start).toFixed(2)} s ×</button>)}
 <button className="prRun" type="button" disabled={!marks.length} onClick={run}>{info.state==='complete'?'Reanalyse clip':'Analyze full clip'}</button></div></fieldset>
 {active&&<><progress max="100" value={info.progress}/><p>{info.stage} · {info.progress}%</p><button type="button" onClick={()=>get('jobs/'+job+'/cancel',{method:'POST',headers}).catch(e=>E(e.message))}>Stop</button></>}
 {error&&<p role="alert">{error}</p>}
 {info.state==='cancelled'&&<p>Cancelled</p>}
 {info.state==='complete'&&<><h3>Last completed review</h3><p>{info.frames} frames · Tracked {info.tracked}s · Review {info.review}s · Gaps {info.gaps}s · Processing {info.elapsed}s · Reused {info.reused} tracking steps</p>
 <video controls playsInline src={url+'review.mp4'}/><div className="prRow"><a download="Precision.mp4" href={url+'review.mp4'}>Video</a><a download="Precision.csv" href={url+'report.csv'}>Frame CSV</a></div></>}
 <small>Green marks a visual match. Amber needs review. This separate check does not change attendance or Fast Scan reports.</small>
 </section>
}
