// Recovery is local to one manual lock. Motion proposes a moving person,
// never grants presence. Compare the original clothing, not a drifting crop.
import {W,H} from './follow.mjs'
export function signature(image,b,previous){
 const [l,t,r,d]=b
 let moved=0,total=0
 const parts=[]
 for(const [lo,hi] of [[.21,.43],[.63,.82]]){
  const pixels=[]
  for(let j=0;j<10;j++)for(let k=0;k<9;k++){
   const x=Math.floor(W*(l+(r-l)*(.31+.0475*k)))
   const y=Math.floor(H*(t+(d-t)*(lo+(hi-lo)*j/10)))
   const i=(y*W+x)*4
   const R=image[i],G=image[i+1],B=image[i+2]
   const lum=(R+2*G+B)/4
   pixels.push([lum,R-G,G-B])
   if(previous&&Math.abs(lum-(previous[i]+2*previous[i+1]+previous[i+2])/4)>24)moved++
   total++
  }
  parts.push(...[0,1,2].map(i=>pixels.map(p=>p[i]).sort((a,b)=>a-b)[i===0?(lo>.5?15:60):45]))
 }
 return {parts,motion:moved/total}
}
export function compatible(a,b){
 const [u,r,g,l,s,k]=a.parts,[U,R,G,L,S,K]=b.parts
 return Math.abs(u-U)<65&&Math.abs(l-L)<63&&Math.hypot(r-R,g-G)<21&&Math.hypot(s-S,k-K)<24&&
 (Math.abs(u-l)<44||(u-l)*(U-L)>0&&Math.abs(U-L)>35)
}
export function recovery(target,boxes,time,look,image,previous){
 const profiles=[target,...(target.views||[]).map(v=>({...target,...v}))]
 const matches=profiles.map(profile=>matchView(profile,boxes,time,look,image,previous)).filter(Boolean)
 if(matches.some(m=>m.ambiguous))return {ambiguous:true}
 const best=matches.sort((a,b)=>b.score-a.score)[0]
 if(!best)return null
 if(matches.some(m=>m.b!==best.b))return {ambiguous:true}
 return best
}
function matchView(target,boxes,time,look,image,previous){
 if(!target?.signature||!target.lock||!previous||target.anchor.length!==375)return null
 const candidates=[]
 for(const b of boxes){
  const [l,t,r,d,c]=b,h=d-t,x=(l+r)/2
  if(c<.4||h<.1||h<1.55*(r-l)||h>8*(r-l))continue
  const sample=signature(image,b,previous)
  if(!compatible(target.signature,sample))continue
  const v=look(b)
  const dot=(i,j,w)=>target.anchor.subarray(i,j).reduce((a,n,k)=>a+n*v[i+k],0)/w
  const top=dot(0,125,.48),legs=dot(250,375,.27),all=dot(0,375,1)
  if(top<.78||legs<.55||all<.77)continue
  const p=target.returning
  const same=p&&time>p.time&&time-p.time<.85&&Math.hypot(x-p.x,d-p.y)<.085&&Math.min(h,p.h)>.68*Math.max(h,p.h)
  const local=!target.recheck&&time-target.last<3&&Math.hypot(target.x-x,target.y-d)<.03&&Math.min(h,target.h)>.85*Math.max(h,target.h)&&all>.91&&c>.70
  if(!same&&!local&&sample.motion<.14)continue
  const origin=same?p.origin:[x,d]
  const distance=Math.hypot(x-origin[0],d-origin[1])
  candidates.push({anchor:target.anchor,signature:target.signature,local,origin,distance,x,y:d,h,b,time,v,n:same?p.n+1:1,score:.6*all+.2*c+.2*Math.min(1,sample.motion*2)})
 }
 candidates.sort((a,b)=>b.score-a.score)
 if(candidates.length>1&&candidates[0].score-candidates[1].score<.1)return {ambiguous:true}
 return candidates[0]||null
}

export function returnView(target,t){
 const p=target.returning
 if(p&&t-p.time<.65&&p.n%3!==0){
   const w=Math.min(1,Math.max(.36,2*p.h)),h=Math.min(1,Math.max(.45,2.6*p.h))
   return [Math.max(0,Math.min(1-w,p.x-w/2)),Math.max(0,Math.min(1-h,p.y-p.h/2-h/2)),w,h]
 }
 return [[0,0,1,1],[0,0,.6,.8],[0,0,1,1],[.4,0,.6,.8]][(target.misses||0)%4]
}
