import {empty, step} from './track.mjs'

export const session = () => ({
  ...empty(), intervals:[], seconds:0, events:[], samples:0, count:0, confirmed:0
})

// Keep elapsed time on the media timeline. Replaying the same range counts once.
function include(ranges, start, end) {
  let i = ranges.length
  while (i && ranges[i-1][0] > end) i--
  const stop = i
  let added = end-start
  while (i && ranges[i-1][1] >= start) {
    const [a,b] = ranges[--i]
    added -= Math.max(0,Math.min(b,end)-Math.max(a,start))
    start = Math.min(a,start)
    end = Math.max(b,end)
  }
  return {ranges:[...ranges.slice(0,i),[start,end],...ranges.slice(stop)], added:Math.max(0,added)}
}

// Break continuity on pause, seek or preview. Keep totals and use fresh track IDs.
export function interrupt(state) {
  return {...state, time:-10, target:null, ready:false, tracks:[], confirmed:0}
}

export function observe(previous, boxes, zone, cut, time, custom=null) {
  if (!Number.isFinite(time) || time<0 || time===previous.time) return previous
  const next = custom ?? step(previous,boxes,zone,cut,time)
  const active = next.tracks.filter(t=>t.hits>=3)
  let {intervals,seconds,events,count}=previous
  // Require a continuing confirmed track across the interval. Never sum people.
  if (active.some(t=>t.hits>3)) {
    const update=include(intervals,previous.time,time)
    intervals=update.ranges
    seconds+=update.added
  }
  for (const t of active) {
    if (t.hits===3) {
      count++
      events=[{time,id:t.id,score:t.box[4],seconds},...events]
    }
  }
  return {...next,confirmed:active.length,intervals,seconds,events,count,samples:previous.samples+1}
}

// The local endpoint accepts 960 x 540. Pad other aspect ratios without stretching.
export function fit(w,h) {
  const scale=Math.min(960/w,540/h)
  const width=Math.round(w*scale),height=Math.round(h*scale)
  return {x:Math.floor((960-width)/2),y:Math.floor((540-height)/2),width,height}
}

export function unpad(boxes,{x,y,width,height}) {
  const clamp=n=>Math.max(0,Math.min(1,n))
  return boxes.map(([l,t,r,b,c])=>[
    clamp((l*960-x)/width),clamp((t*540-y)/height),
    clamp((r*960-x)/width),clamp((b*540-y)/height),c
  ]).filter(([l,t,r,b])=>l<r && t<b)
}

