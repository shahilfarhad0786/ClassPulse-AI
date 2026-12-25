import {useState,useEffect} from 'react'
export default function Seats({video,seats,change,busy}){
 const [img,set]=useState(''),[msg,M]=useState(''),[draft,D]=useState(null),[at,T]=useState('0')
 useEffect(()=>()=>{if(img)URL.revokeObjectURL(img)},[img])
 async function load(){
   M('Loading frame...')
   try{
    const r=await fetch('/precision/'+video+'/frame?at='+Number(at),{cache:'no-store'})
    if(!r.ok||!r.headers.get('content-type')?.startsWith('image/'))throw Error()
    set(URL.createObjectURL(await r.blob()));M('')
   }catch{M('Frame unavailable. Check the time and try again.')}
 }
 function point(e){
  const r=e.currentTarget.getBoundingClientRect(),clip=v=>Math.max(0,Math.min(1,v))
  return [clip((e.clientX-r.left)/r.width),clip((e.clientY-r.top)/r.height)]
 }
 function rect(a,b,c,d){return [Math.min(a,c),Math.min(b,d),Math.max(a,c),Math.max(b,d)]}
 function drag(e,end){
  if(!draft||busy)return
  const z=rect(...draft.slice(0,2),...point(e))
  if(!end)return D([...draft.slice(0,2),...point(e)])
  D(null);if(z[2]-z[0]>.008&&z[3]-z[1]>.008)change([...seats,z])
 }
 return <details style={{width:'100%',padding:12,background:'#f4f7f7',borderRadius:12}}>
 <summary style={{cursor:'pointer',fontWeight:650}}>Ignore student seats ({seats.length}/8)</summary>
 <p>Draw around seated students. Keep aisles clear. The next scan skips boxes centred inside shaded areas, including teachers.</p>
 <label>Video second <input type="number" min="0" value={at} onChange={e=>T(e.target.value)}/></label>
 <button type="button" onClick={load}>Show seats</button>
 <button type="button" disabled={!seats.length} onClick={()=>change(seats.slice(0,-1))}>Undo</button>
 <button type="button" disabled={!seats.length} onClick={()=>change([])}>Clear all</button>
 <small role="status">{msg}</small>
 {img&&<div style={{position:'relative',touchAction:'none',cursor:'crosshair',marginTop:12}} onPointerDown={e=>{if(busy||!e.isPrimary||seats.length>=8)return;e.currentTarget.setPointerCapture(e.pointerId);D([...point(e),...point(e)])}} onPointerMove={e=>drag(e,false)} onPointerUp={e=>drag(e,true)} onPointerCancel={()=>D(null)}>
 <img src={img} alt="Seat selection" draggable={false} style={{display:'block',width:'100%',height:'auto',maxHeight:'none',pointerEvents:'none'}}/>
 {[...seats,...(draft?[rect(...draft)]:[])].map(([x,y,r,b],i)=><span key={i} style={{position:'absolute',left:x*100+'%',top:y*100+'%',width:(r-x)*100+'%',height:(b-y)*100+'%',background:'#ba402444',border:'2px solid #f49049',pointerEvents:'none'}}/>)}</div>}
 <p>Applies to this recording in this browser. Run a new scan after editing. Previous results stay unchanged.</p></details>
}
