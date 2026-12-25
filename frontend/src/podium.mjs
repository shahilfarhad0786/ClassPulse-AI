export function cpViews(t){
 const all=[t,...(t.manual||[]),...(t.views||[])]
 return all.filter((v,i)=>v.anchor&&all.findIndex(a=>a.anchor===v.anchor)===i)
}
export function cpRemember(t,newTarget){
 const manual=t.manual||[{anchor:t.anchor,signature:t.signature,height:t.initialHeight||t.h}]
 const next={anchor:newTarget.anchor,signature:newTarget.signature,height:newTarget.h}
 newTarget.manual=[manual[0],...manual.slice(1).slice(-4),next]
 newTarget.views=newTarget.manual.slice(0,-1)
}
export function cpSimilarity(t,v){
 return Math.max(...cpViews(t).map(p=>p.anchor.reduce((n,x,i)=>n+x*v[i],0)))
}
function cpChoose(t,v,height){
 let chosen=t,best=-Infinity
 for(const ref of cpViews(t)){
   const a=ref.anchor
   const sim=a.reduce((n,x,i)=>n+x*v[i],0)
   if(a.length!==375)return t
   const torso=a.subarray(0,125).reduce((n,x,i)=>n+x*v[i],0)/.48
   const legs=a.subarray(250).reduce((n,x,i)=>n+x*v[i+250],0)/.27
   const scale=ref.height?Math.min(height,ref.height)/Math.max(height,ref.height):0
   const score=.75*sim+.22*Math.min(torso,legs)+.03*scale
   if(score>best){best=score;chosen=ref}
 }
 return chosen
}
// Appearance stays in memory. Keep the original torso, waist and leg colours
// separate so a matching shirt alone cannot substitute another person.
export function shirt(ctx,f,b){
 const [l,t,r,d]=b,w=r-l,h=d-t
 const bins=new Float32Array(3*125)
 for(const [part,lo,hi,weight] of [[0,.20,.43,.48],[1,.43,.59,.25],[2,.60,.82,.27]]){
  const x=Math.round(f.x+f.width*(l+w*.27)), y=Math.round(f.y+f.height*(t+h*lo))
  const a=ctx.getImageData(x,y,Math.max(1,Math.round(f.width*w*.46)),Math.max(1,Math.round(f.height*h*(hi-lo)))).data
  let n=0
  for(let i=0;i<a.length;i+=4){
   const red=a[i]/64,green=a[i+1]/64,blue=a[i+2]/64
   const u=red|0,v=green|0,z=blue|0,base=125*part+25*u+5*v+z
   for(let j=0;j<8;j++){
    bins[base+(j&1?25:0)+(j&2?5:0)+(j&4?1:0)]+=
     (j&1?red-u:1-red+u)*(j&2?green-v:1-green+v)*(j&4?blue-z:1-blue+z)
   }
   n++
  }
  for(let k=125*part;k<125*(part+1);k++)bins[k]=Math.sqrt(weight*bins[k]/n)
 }
 return bins
}
export function podium(prev,boxes,zone,time,look,signal=boxes.length>0,prior=null,returning=null){
 const [l,t,r,d]=zone
 const people=boxes.map(b=>({b,x:(b[0]+b[2])/2,y:b[3],h:b[3]-b[1]}))
 const inside=people.filter(p=>p.x>=l&&p.x<=r&&p.y>=t&&p.y<=d&&p.h>=.13)
 const fresh=time>prev.time&&time-prev.time<=1.5
 const streak=signal?(fresh?prev.streak||0:0)+1:0
 const since=signal?null:(fresh?prev.since??time:time)
 const room=streak>=3?'Room occupied':!signal&&time-since>=5?'No people detected':'Checking room'
 // A lock is a manual choice, valid for this recording until release.
 // Interrupted playback and skips must reacquire before counting.
 let ambiguous=false
 let target=(fresh||prev.target?.lock)?prev.target:null,next=prev.next,tracks=[]
 if(target&&!target.lock&&time-target.last>.65)target=null
 if(target){
  const dt=time-target.last, lost=dt>1.5||dt<0||target.recheck
  const globalSearch=target.lock&&target.signature&&(target.recheck||dt>.65)
  if(globalSearch){
    const nextCandidate=returning?.ambiguous?null:returning
    const resume=nextCandidate&&nextCandidate.n>=3&&(nextCandidate.distance>.022||nextCandidate.local)
    ambiguous=!!returning?.ambiguous
    if(resume){
      const {b,x,y,h,v}=nextCandidate
      if(nextCandidate.anchor&&nextCandidate.anchor!==target.anchor){
        const views=cpViews(target).filter(m=>m.anchor!==nextCandidate.anchor).map(m=>({anchor:m.anchor,signature:m.signature,height:m.height}))
        target={...target,anchor:nextCandidate.anchor,signature:nextCandidate.signature,views}
      }
      target={...target,b,x,y,h,recent:v,last:time,n:target.n+1,justReturned:true,misses:0,missing:false,recheck:false,pending:null,returning:null,weak:false}
    }else{
      const keep=target.returning&&time-target.returning.time<.8&&!ambiguous
      target={...target,returning:nextCandidate||(keep?target.returning:null),missing:true,misses:(target.misses||0)+1,pending:null}
    }
  }else{
  const pool=target.lock?people:inside
  const ranked=pool.map(p=>{
   const ref=prior&&(!lost||(!target.recheck&&dt>=0&&dt<10))?prior:target.b
   const manual=target.lock&&target.anchor.length===375
   const dist=Math.hypot(p.x-(ref[0]+ref[2])/2,p.y-ref[3])
   const guided=manual&&prior&&ref===prior&&!target.recheck
   const height=guided?ref[3]-ref[1]:target.h
   const ratio=Math.min(p.h,height)/Math.max(p.h,height)
   // A saved view can explain a rapid scale change, but never a distant jump.
   const scaleChange=manual&&target.manual?.length>1&&!lost&&p.b[4]>.55&&
     Math.abs(p.x-(ref[0]+ref[2])/2)<.055&&Math.abs(p.b[1]-ref[1])<.12&&
     target.manual.some(m=>m.anchor!==target.anchor&&Math.min(m.height,p.h)>.74*Math.max(m.height,p.h))
   const unusual=(guided&&dist>Math.max(.045,.25*height))
   const radius=manual?(lost ? .32 : Math.min(.34,.045+.31*dt+.025*(target.misses||0))):(lost ? .14 : Math.min(.23,.06+.29*dt))
   const jump=unusual||dist>radius||ratio<(guided ? .67 : lost ? .81 : .66)
   if(jump&&!scaleChange)return null
   const v=look(p.b)
   const similarity=hist=>hist.reduce((s,x,i)=>s+x*v[i],0)
   const profile=manual?cpChoose(target,v,p.h):target
   const anchor=similarity(profile.anchor)
   const recent=Math.max(similarity(target.recent||target.anchor),profile!==target?anchor:0)
   if(jump&&(profile===target||anchor<.92||!target.manual.some(m=>m.anchor===profile.anchor&&Math.min(m.height,p.h)>.74*Math.max(m.height,p.h))))return null
   const sim=lost?anchor:Math.max(anchor,.32*anchor+.68*recent)
   const nearby=dt<.55&&dist<.055&&ratio>.76
   const stationary=dist<.042&&ratio>.81&&recent>.86&&anchor>.62&&!target.recheck
   if(!stationary&&sim<(lost ? .93 : dt>.55 ? .86 : nearby ? .67 : .72))return null
   if(anchor<.55)return null
   if(manual){
     const local=(guided||target.justReturned)&&!lost&&dt<.85&&dist<.035&&ratio>.73&&recent>.87&&anchor>.79&&p.b[4]>.50
     const recovering=lost||target.missing&&!local
     const torso=profile.anchor.subarray(0,125).reduce((sum,a,i)=>sum+a*v[i],0)/.48
     const legs=profile.anchor.subarray(250).reduce((sum,a,i)=>sum+a*v[i+250],0)/.27
     if(anchor<(recovering ? .85 : .74)||torso<(recovering ? .79 : .67)||legs<(recovering ? .62 : .44))return null
     if(!jump&&!lost&&dt<.6&&Math.hypot(p.x-target.x,p.y-target.y)>.07+.32*dt)return null
     if(dist>.13&&anchor<.91)return null
     if(p.b[4]<.30&&(anchor<.88||dist>.045||recovering&&!guided))return null
     if(p.b[4]<.25&&(!guided||ratio<.78||anchor<.91||dist>.03||recent<.87))return null
     return {p,v,profile,jump,score:.43*anchor+.18*recent+.29*Math.exp(-dist*13)+.10*ratio}
   }
   return {p,v,score:.60*sim+.28*Math.exp(-dist*10)+.12*ratio}
  }).filter(Boolean).sort((a,b)=>b.score-a.score)
  ambiguous=ranked.length>1&&ranked[0].score-ranked[1].score<=(lost ? .12 : .07)
  const strict=target.lock&&target.anchor.length===375
  if(strict&&ranked.length>1&&ranked[0].score-ranked[1].score<.11)ambiguous=true
  const winner=ranked[0]?.p
  const retry=strict&&(ranked[0]?.jump||lost||target.missing||winner?.b[4]<.25&&!target.weak)&&winner&&!ambiguous
  const stable=retry&&target.pending&&(!ranked[0].jump||target.pending.ref===ranked[0].profile.anchor)&&time>target.pending.time&&time-target.pending.time<.65&&
    Math.hypot(winner.x-target.pending.x,winner.y-target.pending.y)<.065
  if(retry&&!stable){
    target={...target,missing:true,pending:{...winner,time,ref:ranked[0].profile.anchor},misses:(target.misses||0)+1}
  }else if(ranked.length&&!ambiguous){
    const top=ranked[0]
    if(top.profile&&top.profile!==target){
      const views=cpViews(target).filter(q=>q.anchor!==top.profile.anchor).map(q=>({anchor:q.anchor,signature:q.signature,height:q.height}))
      target={...target,anchor:top.profile.anchor,signature:top.profile.signature,views}
    }
    target={...target,...top.p,justReturned:false,returning:null,weak:top.p.b[4]<.25,last:time,n:target.n+1,recheck:false,missing:false,misses:0,pending:null,
      recent:top.score>.73?top.v:target.recent}
  }else if(!target.lock)target=null
  else target={...target,missing:true,pending:null,misses:(target.misses||0)+1}
 }
 }
 if(!target&&inside.length===1){
  const p=inside[0]
  target={...p,id:next++,anchor:look(p.b),last:time,start:time,n:1,lock:false}
 }
 const seen=!!target&&!target.missing&&!target.recheck&&target.last===time
 const ready=seen&&!target.lock&&inside.length===1&&time-target.start>=2&&target.n>=4
 if(seen){
  const hits=target.lock?(fresh&&prev.confirmed&&time-prev.time<=.6?4:3):1
  tracks=[{id:target.id,box:target.b,inside:inside.some(p=>p.b===target.b),hits}]
 }
 return {target,ambiguous,streak,since,room,time,next,tracks,ready,zoneCount:inside.length,
  label:target?.lock?(seen?'Teacher tracked':'Rechecking'):ready?'Verify candidate':seen?'Checking podium':'No teacher confirmed'}
}
