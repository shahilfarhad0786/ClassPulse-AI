function overlap(a,b){
 const [x,y,X,Y]=a,[l,t,r,d]=b
 const i=Math.max(0,Math.min(X,r)-Math.max(x,l))*Math.max(0,Math.min(Y,d)-Math.max(y,t))
 return i/((X-x)*(Y-y)+(r-l)*(d-t)-i+1e-9)
}
export function step(state,boxes,zone,cut,time){
 const delta=time-state.time
 const pool=delta>0 && delta<=1.5 ? [...state.tracks] : []
 let next=state.next
 const tracks=boxes.filter(b=>b[4]>=cut).map(b=>{
   const x=(b[0]+b[2])/2,y=b[3]
   const inside=x>=zone[0]&&x<=zone[2]&&y>=zone[1]&&y<=zone[3]
   const scores=pool.map(p=>overlap(p.box,b)),best=Math.max(...scores)
   const old=best>=.3?pool.splice(scores.indexOf(best),1)[0]:null
   return {id:old?.id??next++,box:b,inside,hits:inside?(old?.hits||0)+1:0}
 })
 return {next,tracks,time}
}
export const empty=()=>({next:1,tracks:[],time:-10})
export const clock=t=>[Math.floor(t/3600),Math.floor(t/60)%60,Math.floor(t)%60].map(x=>String(x).padStart(2,'0')).join(':')
