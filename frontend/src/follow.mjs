// Frame-rate visual correction between neural detections. No inference queue.
// Work on a small, unpadded frame. Re-anchor to actual detector measurements.
export const W=384,H=216

export function patch(image,box){
  const [l,t,r,b]=box, xy=[], rgb=[]
  for(let row=0;row<11;row++)for(let col=0;col<9;col++){
    const x=Math.max(0,Math.min(W-1,Math.floor(W*(l+(r-l)*(.19+.0775*col)))))
    const y=Math.max(0,Math.min(H-1,Math.floor(H*(t+(b-t)*(.16+.05*row)))))
    const i=4*(y*W+x)
    xy.push(i)
    rgb.push(image[i],image[i+1],image[i+2])
  }
  return {xy,rgb,box,dx:0,dy:0}
}

// Compare a shrinking or growing torso around the best translation.
export function follow(p,image,reach=5){
  let result=translate(p,image,reach)
  if(p.error<3||!Number.isFinite(p.error))return result
  const [l,t,r,b]=p.box,x=(l+r)/2,y=t+.41*(b-t)
  const dx=p.dx,dy=p.dy
  for(const scale of [.955,1.045]){
    const box=[x+(l-x)*scale,y+(t-y)*scale,x+(r-x)*scale,y+(b-y)*scale]
    if(box[3]-box[1]<.055||box[2]-box[0]<.012)continue
    const test=patch(image,box)
    test.rgb=p.rgb;test.dx=dx;test.dy=dy
    const moved=translate(test,image,2)
    if(moved&&test.error+1.1<p.error){
      result=moved;p.error=test.error
    }
  }
  return result
}

export function freeze(s){
  return s.target?.lock?{...s,time:-10,ready:false,label:'Paused'}:suspend(s)
}
export function resumable(snapshot,target,time){
  return !!(snapshot&&target?.lock&&!target.recheck&&snapshot.id===target.id&&
    Math.abs(snapshot.at-time)<.25&&time-snapshot.last<10)
}
export function searchView(target,zone,prior){
  if(!prior||!target?.lock)return focus(target,zone)
  const misses=(target.misses||0)%5
  return focus({...target,b:prior,misses:[0,1,2,0,1][misses]},zone)
}
export function thresholdFor(target,prior){
  return target?.lock&&prior&&prior[3]-prior[1]<.34 ? .15 : .25
}


function translate(p,image,reach=5){
  const {xy,rgb,box,dx,dy}=p
  const [l,t,r,b]=box
  let xBest=0,yBest=0,best=Infinity
  function compare(x,y){
    if(l*W+x<0||r*W+x>W||t*H+y<0||b*H+y>H)return
    const offset=(y*W+x)*4
    let err=0
    for(let i=0,k=0;i<xy.length;i++){
      const j=xy[i]+offset
      err+=Math.abs(image[j]-rgb[k++])+Math.abs(image[j+1]-rgb[k++])+Math.abs(image[j+2]-rgb[k++])
      if(err>best*rgb.length)return
    }
    const cost=err/rgb.length+.3*(Math.abs(x-dx)+Math.abs(y-dy))
    if(cost<best){best=cost;xBest=x;yBest=y}
  }
  compare(dx,dy)
  const step=reach<=8?1:2
  for(let y=dy-reach;y<=dy+reach;y+=step)
    for(let x=dx-reach;x<=dx+reach;x+=step)compare(x,y)
  const a=xBest,c=yBest
  for(let y=c-1;y<=c+1;y++)for(let x=a-1;x<=a+1;x++)compare(x,y)
  p.error=best
  if(best>36)return null
  p.dx=xBest;p.dy=yBest
  return [l+xBest/W,t+yBest/H,r+xBest/W,b+yBest/H]
}

// Manual selection survives pause, temporary occlusion and seeking.
// Rechecks never grant attendance for unobserved time.
export function suspend(s,seek=false){
  const target=s.target?.lock?{...s.target,returning:seek?null:s.target.returning,pending:seek?null:s.target.pending,recheck:seek||s.target.recheck}:null
  return {...s,tracks:[],confirmed:0,ready:false,time:-10,target,zoneCount:0,
    label:target?'Rechecking':'No teacher confirmed',room:'Checking room'}
}
export function pick(s,box,anchor,time){
  const [l,t,r,b]=box
  return {...suspend(s),next:s.next+1,target:{b:box,x:(l+r)/2,y:b,h:b-t,anchor,
    id:s.next,lock:true,last:time,start:time,n:1},label:'Teacher selected'}
}

export function exportReview(s,zone){
  const rows=['start_seconds,end_seconds,tracked_seconds,status,podium_left,podium_top,podium_right,podium_bottom']
  if(!s.intervals.length)rows.push(['','','0','no_confirmed_time',...zone].join(','))
  for(const [a,b] of s.intervals)rows.push([a.toFixed(3),b.toFixed(3),(b-a).toFixed(3),'tracked',...zone].join(','))
  return rows.join('\r\n')
}

// Zoom inference around the selection. Inverse coordinates are also used
// for colour sampling. The visible recording is never stretched or cropped.
export function focus(target,zone){
  const clamp=(v,max)=>Math.min(max,Math.max(0,v))
  if(!target&&!zone)return [0,0,1,1]
  let x,y,w,h
  if(target){
    if(target.lock&&!target.pending&&(target.recheck||(target.misses>=2&&target.misses%3===2)))return [0,0,1,1]
    const [l,t,r,b]=target.pending?.b||target.b
    // Vary context following a miss to avoid repeating a bad crop.
    const scale=target.lock&&target.misses&&!target.pending?1.55:[1,.80,1.24,.90,1.5][(target.misses||0)%5]
    h=clamp(Math.max(.16,1.7*(b-t))*scale,1)
    w=clamp(Math.max(.13,3.25*(r-l)*scale,h*.64),1)
    x=(l+r)/2;y=(t+b)/2
  }else{
    const [l,t,r,b]=zone
    w=clamp(Math.max(.42,(r-l)+.24),1)
    h=clamp(Math.max(.6,(b-t)+.50),1)
    x=(l+r)/2;y=(t+b)/2-.15
  }
  return [clamp(x-w/2,1-w),clamp(y-h/2,1-h),w,h]
}

export function mapping([x,y,w,h]){
  return {x:-960*x/w,y:-540*y/h,width:960/w,height:540/h}
}

