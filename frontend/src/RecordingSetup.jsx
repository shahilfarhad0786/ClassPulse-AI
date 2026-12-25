import {useEffect, useState} from 'react'
import Classroom from './Classroom.jsx'
import './recording-setup.css'

const empty = {room:'', start:''}
function matches(a,b) {
  return !!a && !!b && a.room===b.room && Date.parse(a.start+'+05:30')===Date.parse(b.start+'+05:30')
}

export default function RecordingSetup({videoId,onScan}) {
  const [fields, setFields] = useState(empty)
  const [saved, setSaved] = useState(null)
  const [camera, setCamera] = useState({})
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(()=>{onScan?.(busy)},[busy,onScan])
  const ready = matches(saved,fields)
  useEffect(()=>{
    const ctl = new AbortController()
    let active = true
    const timer = setTimeout(()=>ctl.abort(),10000)
    async function load(){
      try {
        const response = await fetch('/videos/'+videoId+'/metadata',{signal:ctl.signal,cache:'no-store'})
        if (!response.ok) throw Error()
        const {saved, camera} = await response.json()
        if (!active) return
        setCamera(camera)
        setSaved(saved)
        setFields(saved || {room:camera.room||'',start:camera.start||''})
      } catch {
        if (active) setError('Auto-fill unavailable. Enter details manually.')
      } finally {
        clearTimeout(timer)
        if (active) setLoading(false)
      }
    }
    load()
    return ()=>{active=false;clearTimeout(timer);ctl.abort()}
  },[videoId])

  function edit(patch){
    setFields({...fields,...patch})
    setError('')
  }
  async function save(event){
    event.preventDefault()
    const room = fields.room.trim()
    if (!room) return setError('Enter a room.')
    setSaving(true)
    setError('')
    try {
      const response = await fetch('/videos/'+videoId+'/metadata', {
        method:'PUT', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({room, recording_started_at:fields.start+'+05:30'})
      })
      const result = await response.json()
      if (!response.ok || !result.saved || result.video_id!==videoId) throw Error()
      const next = {...fields,room:result.room}
      setFields(next)
      setSaved(next)
    } catch {
      setError('Could not save. Check the room and time.')
    } finally {
      setSaving(false)
    }
  }
  const suggestion = {room:camera.room||fields.room, start:camera.start}
  const differ = camera.start && !matches(suggestion,fields)
  const status = loading?'Reading CCTV…':ready?'Saved':differ?'Edited':camera.start?'From CCTV':'Manual entry'
  return <>
    <section className="cp-setup">
      <div className="rowCP"><h2>Recording details</h2><span role="status" className="tagCP">{status}</span></div>
      <form onSubmit={save}>
        <fieldset disabled={loading||saving||busy}>
          <label>Room<input required maxLength={100} value={fields.room} name="room" placeholder={camera.camera||'Room number'} onChange={e=>edit({room:e.target.value})}/></label>
          <label>Recording start (IST)<input type="datetime-local" name="start" step="1" required value={fields.start} onChange={e=>edit({start:e.target.value})}/></label>
          <button disabled={ready} type="submit">{saving?'Saving…':'Save details'}</button>
        </fieldset>
      </form>
      {differ&&<div className="cp-suggest"><span>CCTV · {camera.room||camera.camera||'Start'} · {camera.start.replace('T',' ')}</span>
        <button type="button" disabled={busy||saving} onClick={()=>edit(suggestion)}>Use CCTV details</button></div>}
      {camera.camera&&!fields.room&&<small>{camera.camera} · Enter the room number.</small>}
      {camera.clock_warning&&<small className="cp-drift">Camera clock differs from playback. Report times are estimates.</small>}
      {error&&<p role="alert">{error}</p>}
    </section>
    <Classroom video={videoId} ready={ready&&!saving} saved={saved} onBusy={setBusy}/>
  </>
}
