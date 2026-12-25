import { useEffect, useState } from 'react'

export default function CameraZone({videoId}) {
  const [zone, setZone] = useState(null)
  const [message, setMessage] = useState('')
  useEffect(() => {
    fetch(`/videos/${videoId}/zone`).then(r => {
      if (!r.ok) throw new Error()
      return r.json()
    }).then(setZone).catch(() => setMessage('Unable to load camera settings.'))
  }, [videoId])
  async function save() {
    if (zone.left >= zone.right || zone.top >= zone.bottom) {
      setMessage('Move the left and top edges inside the opposite edges.')
      return
    }
    try {
      const r = await fetch(`/videos/${videoId}/zone`, {
        method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(zone)
      })
      setMessage(r.ok ? 'Zone saved for this recording.' : 'Could not save the zone.')
    } catch { setMessage('Connection interrupted. Retry saving.') }
  }
  return <details><summary>Camera preview &amp; teaching zone</summary>
    <p>Place the box where the teacher stands. Detection uses the bottom-center point of each person.</p>
    {zone && <><div className="camera-preview"><img src={`/videos/${videoId}/evidence?seconds=0`} alt="First frame of the uploaded recording"/>
      <div style={{left:zone.left*100+'%', top:zone.top*100+'%', width:Math.max(0,zone.right-zone.left)*100+'%',height:Math.max(0,zone.bottom-zone.top)*100+'%'}}/></div>
      <div className="sliders">{Object.entries({left:'Left',right:'Right',top:'Top',bottom:'Bottom',min_height:'Minimum person height'}).map(([key,label]) =>
        <label key={key}>{label} · {Math.round(zone[key]*100)}%<input type="range" min={key==='min_height'?1:0} max="100" value={Math.round(zone[key]*100)} onChange={e=>{setZone({...zone,[key]:Number(e.target.value)/100});setMessage('Unsaved changes')}}/></label>)}</div>
      <button onClick={save}>Save camera zone</button></>}
    <p role="status">{message}</p></details>
}
