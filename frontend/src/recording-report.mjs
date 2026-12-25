/** Summarise consecutive sample intervals on the recording clock.
 * Read the four fixed fields only. The JSON and box fields can contain commas.
 */
export function reportReader(data, timetable=[]) {
  const origin=Date.parse(data.origin)
  if(!Number.isFinite(origin))throw Error('Missing recording start')
  const saved=data.sessions||[]
  const periods=(saved.length?saved.map(s=>({
    period:s.period, assigned_teacher:s.teacher,start:s.scheduled_start,end:s.end_assessment.scheduled_end,saved:s
  })):timetable.filter(t=>t.room.trim().toLowerCase()===data.room.trim().toLowerCase()))
    .map(t=>({...t,from:(Date.parse(t.start)-origin)/1000,to:(Date.parse(t.end)-origin)/1000}))
    .filter(t=>t.to>0 && t.from<t.to).sort((a,b)=>a.from-b.from)
  const make=(from,to)=>({from,to,first:null,last:null,detected:0,covered:0,count:0,hits:0})
  const all=make(0,Infinity)
  const list=periods.map(p=>({...p,...make(p.from,p.to)}))
  let prev,step,carry='',header=false
  const sampled=data.interval>0||['fast','detailed','balanced'].includes(data.mode)
  function account(block,at,yes) {
    if(at<block.from||at>=block.to)return
    block.count++
    if(yes){
      block.first??=at
      block.last=at
      block.hits++
    }
  }
  function advance(end) {
    if(!prev||prev.unknown)return
    const delta=end-prev.at
    const maxGap=data.max_gap??(sampled?3:Math.min(3,Math.max(.25,3*(step||1/25))))
    if(delta<=0||delta>maxGap+1e-6)return
    for(const b of [all,...list]){
      if(end<=b.from||prev.at>=b.to||(prev.at<b.from&&end>=b.to))continue
      const secs=Math.min(end,b.to)-Math.max(prev.at,b.from)
      b.covered+=secs
      if(prev.yes)b.detected+=secs
    }
  }
  function line(row) {
    if(!row.trim())return
    if(!header){header=true;return}
    const [i,t,,flag]=row.split(',',4)
    const at=Number(t),yes=flag==='YES'
    if(Number(i)!==all.count+1||!t||!Number.isFinite(at)||at<0||(prev&&prev.at>=at)||(!yes&&flag!=='NO'&&flag!=='No data'))throw Error('Invalid sample row')
    if(prev&&!step)step=at-prev.at
    advance(at)
    account(all,at,yes)
    for(const b of list)account(b,at,yes)
    prev={at,yes,unknown:flag==='No data'}
  }
  function push(chunk) {
    const lines=(carry+chunk).split(/\r?\n/)
    carry=lines.pop()
    for(const row of lines)line(row)
  }
  function finish() {
    if(carry)line(carry)
    if(!prev||all.count!==data.frames)throw Error('Incomplete results')
    const duration=data.duration>prev.at?data.duration:prev.at
    all.to=duration
    advance(duration)
    const finalise=b=>({...b,length:b.to-b.from,missing:Math.max(0,b.to-b.from-b.covered)})
    return {origin,all:finalise(all),classes:list.filter(b=>b.from<duration).map(finalise),sampled,estimatedEnd:!(data.duration>prev.at)}
  }
  return {push,finish}
}

export async function readReport(run,data,signal) {
  const get=path=>fetch(path,{signal,cache:'no-store'}).then(r=>{
    if(!r.ok)throw Error('Report unavailable')
    return r
  })
  const [response,slots]=await Promise.all([
    get('/classroom/'+run+'/frames'),
    data.sessions?.length?[]:get('/timetable').then(r=>r.json()).catch(()=>null)
  ])
  const report=reportReader(data,slots||[])
  if(response.body?.getReader){
    const reader=response.body.getReader(),decoder=new TextDecoder()
    try{
      for(;;){
        const {value,done}=await reader.read()
        if(done)break
        report.push(decoder.decode(value,{stream:true}))
      }
      report.push(decoder.decode())
    } finally {reader.releaseLock()}
  } else report.push(await response.text())
  return {...report.finish(),timetableUnavailable:slots===null}
}
