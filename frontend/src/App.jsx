import {RecentRuns,LiveBoard,SimulationReports} from './Classroom.jsx'
import AnalysisJobs from './AnalysisJobs.jsx'

import Studio from './Studio.jsx'
import PodiumReview from './PodiumReview.jsx'
import CameraZone from './CameraZone.jsx'
import Shell from './Shell.jsx'
import { Overview, ReportList } from './Overview.jsx'
import { useEffect, useState } from 'react'

import RecordingSetup from './RecordingSetup.jsx'

function formatIndiaTime(value) {
  return new Date(value).toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    dateStyle: 'medium',
    timeStyle: 'medium',
  })
}

function processingNote(info) {
  if (!info) return ''
  return ' ' + info.mode + ' / ' + (info.device === 'cuda' ? 'GPU' : 'CPU') + ' / ' + info.elapsed_seconds + 's elapsed.'
}

function VideoAnalysis({ videoId }) {
  const [speedMode, setSpeedMode] = useState('balanced')
  const [running, setRunning] = useState(false)
  const [message, setMessage] = useState('')
  const [observations, setObservations] = useState(null)
  const [assessment, setAssessment] = useState(null)
  const [sampleIndex, setSampleIndex] = useState(0)
  const previewSample = observations?.[sampleIndex]

  const [reports, setReports] = useState([])
  const [rowPage, setRowPage] = useState(0)
  useEffect(() => {
    const params = new URLSearchParams(location.search)
    if (params.get('result') !== '1' || params.get('recording') !== videoId) return
    const controller = new AbortController()
    fetch('/videos/'+videoId+'/jobs/result', {signal:controller.signal})
      .then(r => { if (!r.ok) throw new Error(); return r.json() })
      .then(r => {
        setObservations(r.observations)
        setAssessment(r.start_assessment)
        setReports(r.start_assessment?.events ?? [])
        setSpeedMode(r.processing?.mode ?? 'balanced')
          setMessage('Saved analysis loaded.' + processingNote(r.processing))
      }).catch(() => {if (!controller.signal.aborted) setMessage('Could not load the saved result.')})
    return () => controller.abort()
  }, [videoId])
  const [analysisMode, setAnalysisMode] = useState(null)
  useEffect(() => {
    if (!analysisMode) return
    const controller = new AbortController()
    async function showProgress() {
      try {
        const response = await fetch(`/videos/${videoId}/analysis/progress`, {signal: controller.signal, cache: 'no-store'})
        if (!response.ok) return
        const {processed_seconds: time} = await response.json()
        if (typeof time === 'number' && !controller.signal.aborted) {
          setMessage(`${analysisMode}: processed ${Math.floor(time / 60)}m ${Math.floor(time % 60)}s of footage.`)
        }
      } catch { /* The analysis request reports any final error. */ }
    }
    const timer = setInterval(showProgress, 3000)
    return () => { clearInterval(timer); controller.abort() }
  }, [analysisMode, videoId])
  async function runLive() {
    setRowPage(0)
    setRunning(true)
    setObservations([])
    setReports([])
    setAssessment(null)
    setMessage('Starting simulated live replay…')
    try {
      const seats=JSON.parse(localStorage.getItem('seats:'+videoId)||'[]')
      const response = await fetch(`/videos/${videoId}/live`, {
        method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({seats})
      })
      if (!response.ok) throw new Error((await response.json()).detail)
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
      let buffer = ''
      let finished = false
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += value
        const lines = buffer.split('\n')
        buffer = lines.pop()
        for (const line of lines) {
          const item = JSON.parse(line)
          if (item.error) throw new Error(item.error)
          if (item.done) {
            finished = true
            setAssessment(item.assessment)
            setMessage('Replay complete.')
          } else {
            setObservations(previous => [...previous, item.sample])
            setReports(item.reports)
            setMessage(`Live · ${item.status} · ${item.sample.timestamp_seconds.toFixed(1)} s`)
          }
        }
      }
      if (!finished) throw new Error('Replay connection interrupted.')
    } catch (error) {
      setMessage(error.message)
    } finally {
      setRunning(false)
    }
  }

  async function runAnalysis(preview) {
    setRowPage(0)
    setSampleIndex(0)
    setReports([])
    setRunning(true)
    setAnalysisMode(preview ? 'Preview' : null)
    setMessage(preview ? 'Preparing preview.' : 'Submitting recording.')
    setObservations(null)
    setAssessment(null)
    try {
      const response = await fetch(`/videos/${videoId}/${preview ? 'preview?seconds='+preview+'&' : 'jobs?'}mode=${speedMode}`, { method: 'POST' })
      if ([404, 405].includes(response.status)) {
        setMessage('Check that the recording exists and the updated server is running.')
        return
      }
      const result = await response.json()
      if (!response.ok) {
        setMessage(typeof result.detail === 'string' ? result.detail : 'Analysis failed.')
        return
      }
      if (!preview) {
        setMessage(result.state === 'complete' ? 'Already analyzed. Choose View result under Background analyses.' : 'Background analysis scheduled. You can close this tab and return to Overview.')
        return
      }
      setObservations(result.observations)
      setAssessment(result.start_assessment ?? null)
      setReports(result.start_assessment?.events ?? [])
      setMessage('Preview complete. '+result.observations.length+' samples.' + processingNote(result.processing))
    } catch {
      setMessage('Could not complete analysis. Check the backend connection and retry.')
    } finally {
      setAnalysisMode(null)
      setRunning(false)
    }
  }

  return (
    <section>
      <h2>Video analysis</h2>
      <fieldset className="cp-speed" disabled={running}>
        <legend>Analysis speed</legend>
        <div>{[['fast','Fast','Every 2.5 seconds'],['balanced','Balanced','Every 2 seconds'],['detailed','Detailed','Every second']].map(([id,title,detail]) =>
          <button key={id} type="button" aria-pressed={speedMode===id} onClick={() => setSpeedMode(id)}>
            <strong>{title}</strong><small>{detail}</small>
          </button>
        )}</div>
        <p>{speedMode==='fast' ? 'Quick scan for long recordings. Short events may be missed.' : speedMode==='balanced' ? 'Recommended for most uploads. Uses GPU acceleration when available.' : 'Samples more often for short events. Takes longer to process.'}</p>
      </fieldset>
      <p>Presence means someone was detected in the teaching zone on consecutive samples. A student or another staff member can also count.</p>
      <button type="button" onClick={() => runAnalysis(10)} disabled={running}>Quick check (10s)</button>
      <button type="button" onClick={() => runAnalysis(60)} disabled={running}>Preview first minute</button>
      <button type="button" onClick={() => runAnalysis(0)} disabled={running}>Analyze in background</button>
      <p role="status">{message}</p>
      {previewSample?.preview_image && (
        <figure>
          <img src={previewSample.preview_image} style={{maxWidth:'100%'}} alt={`Teaching zone and person detections at ${previewSample.timestamp_seconds} seconds`}/>
          <figcaption>Blue outlines the teaching zone. Green boxes count towards presence. Orange boxes show people outside the zone or below the minimum height.</figcaption>
          <label>Review sample at {previewSample.timestamp_seconds.toFixed(2)} s
            <input type="range" min="0" max={observations.length-1} value={sampleIndex} onChange={event=>setSampleIndex(Number(event.target.value))}/>
          </label>
          <p>{previewSample.zone_person_count} counted in zone{previewSample.zone_person_count > 1 ? ' · Multiple people. Check who is teaching.' : ''}</p>
        </figure>
      )}
      <p>Live replay uses teacher tracking, automatic seat checks, saved seat masks and the teaching zone. Review uncertain events manually.</p>
      <button type="button" disabled={running} onClick={runLive}>Simulated live replay</button>
      {['Class Start Report', 'Early End Report'].map(name => (
        <section key={name}><h3>{name}</h3>
          {reports.filter(r => r.report === name).length === 0 && <p>No events.</p>}
          {reports.filter(r => r.report === name).map((r, index) => (
            <article key={index}>
              <p>{r.room} · {r.period} · {r.teacher} · {r.status}</p>
              <p>Scheduled {formatIndiaTime(r.scheduled)} · Actual {r.actual ? formatIndiaTime(r.actual) : 'Not attended'}</p>
              {r.minutes !== null && <p>{r.minutes} minutes {name === 'Early End Report' ? 'early' : 'late'}</p>}
              {r.return_time && <p>Returned {formatIndiaTime(r.return_time)}</p>}
              {r.evidence_seconds.map((t, i) => <p key={i}><a href={`/videos/${videoId}/evidence?seconds=${t}`} target="_blank" rel="noreferrer">Evidence at {t.toFixed(1)} s</a></p>)}
            </article>
          ))}
        </section>
      ))}
      {assessment && (
        <section aria-label="Class start">
          <h3>Class start</h3>
          <p role="status">{assessment.status}</p>
          {assessment.scheduled_start && (
            <p>Scheduled ({assessment.period}) {formatIndiaTime(assessment.scheduled_start)}</p>
          )}
          {assessment.first_confirmed_at && (
            <p>Presence confirmed at {formatIndiaTime(assessment.first_confirmed_at)}</p>
          )}
        </section>
      )}
      {assessment?.end_assessment && (
        <section aria-label="Class end">
          <h3>Class end</h3>
          <p role="status">{assessment.end_assessment.status}</p>
          <p>Scheduled end {formatIndiaTime(assessment.end_assessment.scheduled_end)}</p>
          {assessment.end_assessment.departure_observed_at && (
            <p>Departure estimated at {formatIndiaTime(assessment.end_assessment.departure_observed_at)}</p>
          )}
        </section>
      )}
      {assessment?.presence_summary && (
        <section aria-label="Presence summary">
          <h3>Presence summary</h3>
          <div className="metric-grid">
            <div><span>Footage coverage</span><strong>{assessment.presence_summary.coverage_percent.toFixed(2)}%</strong><progress max="100" value={assessment.presence_summary.coverage_percent} /></div>
            <div><span>Full-class presence</span><strong>{assessment.presence_summary.class_presence_percent === null ? 'Pending' : assessment.presence_summary.class_presence_percent.toFixed(2) + '%'}</strong></div>
          </div>
          <p>Confirmed presence {assessment.presence_summary.detected_minutes.toFixed(2)} min</p>
          <p>Covered without confirmation {assessment.presence_summary.undetected_minutes.toFixed(2)} min</p>
                    <p>75% criterion · {assessment.presence_summary.class_presence_percent === null ? 'Insufficient footage' : (assessment.presence_summary.meets_75 ?? assessment.presence_summary.class_presence_percent >= 75) ? 'YES' : 'NO'}</p>
          <p>Missing footage {assessment.presence_summary.missing_minutes.toFixed(2)} min</p>
          <p>
            {assessment.presence_summary.class_presence_percent === null
              ? 'Full-class presence percentage needs complete footage.'
              : `Full-class presence ${assessment.presence_summary.class_presence_percent.toFixed(2)}%`}
          </p>
        </section>
      )}
      {observations && (
        <table>
          <thead>
            <tr>
              <th scope="col">Video time (s)</th>
              <th scope="col">Person in zone</th>
              <th scope="col">Zone presence confirmed</th><th scope="col">Person detection score</th>
            </tr>
          </thead>
          <tbody>
            {observations.slice(rowPage*100, (rowPage+1)*100).map((observation) => (
              <tr key={observation.timestamp_seconds}>
                <td>{observation.timestamp_seconds.toFixed(2)}</td>
                <td>{observation.uncertain ? 'No data' : observation.person_in_zone ? 'Yes' : 'No'}</td>
                <td>{observation.uncertain ? 'No data' : observation.checking ? 'Checking' : observation.presence_confirmed ? 'Yes' : 'No'}</td>
                <td style={{background: observation.person_confidence == null ? 'transparent' : observation.person_confidence >= .9 ? '#c5e8c7' : observation.person_confidence >= .7 ? '#ffe69b' : '#ffc2bd', color: observation.person_confidence == null ? 'inherit' : '#182621'}}>
                  {observation.person_confidence == null ? 'N/A' : `${(100*observation.person_confidence).toFixed(1)}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {observations?.length > 100 && <p>
        <button type="button" disabled={!rowPage} onClick={()=>setRowPage(rowPage-1)}>Previous samples</button>
        {' '}Page {rowPage+1} of {Math.ceil(observations.length/100)}{' '}
        <button type="button" disabled={(rowPage+1)*100>=observations.length} onClick={()=>setRowPage(rowPage+1)}>Next samples</button>
      </p>}
    </section>
  )
}
function Timetable({slots,setSlots,revision,setScheduleError}) {
  const [message, setMessage] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    fetch('/timetable', { signal: controller.signal })
      .then((response) => {
        if (!response.ok) throw new Error()
        return response.json()
      })
      .then(data=>{setSlots(data);setScheduleError('')})
      .catch(() => {
        if (!controller.signal.aborted) setScheduleError('Timetable could not be loaded.')
      })
    return () => controller.abort()
  }, [revision,setSlots,setScheduleError])

  async function saveSlot(event) {
    event.preventDefault()
    const form = event.currentTarget
    const fields = Object.fromEntries(new FormData(form))
    const { date, start, end, ...labels } = fields
    setSaving(true)
    try {
      const response = await fetch('/timetable', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...labels,
          start: `${date}T${start.length === 5 ? start + ':00' : start}+05:30`,
          end: `${date}T${end.length === 5 ? end + ':00' : end}+05:30`,
        }),
      })
      const result = await response.json()
      if (!response.ok) {
        setMessage(typeof result.detail === 'string' ? result.detail : 'Check the slot details.')
        return
      }
      setSlots((previous) => [...previous, result].sort((a, b) => Date.parse(a.start) - Date.parse(b.start)))
      setMessage('Slot saved.')
      form.reset()
    } catch {
      setMessage('Could not confirm the save. Refresh the timetable before retrying.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <details open>
      <summary>Timetable</summary>
      <form onSubmit={saveSlot}>
        <fieldset disabled={saving}>
          <legend>Add class slot (India time)</legend>
          <p><label>Room <input name="room" required maxLength={100} /></label></p>
          <p><label>Period <input name="period" required maxLength={100} /></label></p>
          <p><label>Assigned teacher <input name="assigned_teacher" required maxLength={100} /></label></p>
          <p><label>Date <input name="date" type="date" required /></label></p>
          <p><label>Start <input name="start" type="time" step="1" required /></label></p>
          <p><label>End <input name="end" type="time" step="1" required /></label></p>
          <button type="submit">{saving ? 'Saving…' : 'Add slot'}</button>
        </fieldset>
      </form>
      <p role="status">{message}</p>
      {slots.length > 0 && (
        <table>
          <thead><tr><th>Room</th><th>Period</th><th>Teacher</th><th>Start</th><th>End</th></tr></thead>
          <tbody>
            {slots.map((slot, index) => (
              <tr key={index}>
                <td>{slot.room}</td><td>{slot.period}</td><td>{slot.assigned_teacher}</td>
                <td>{formatIndiaTime(slot.start)}</td><td>{formatIndiaTime(slot.end)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </details>
  )
}

export default function App({rows,refresh,loading,historyError,logout}) {
  const [slots,setSlots]=useState([])
  const [revision,bump]=useState(0)
  const [scheduleError,setScheduleError]=useState('')
  function reload(){refresh();bump(i=>i+1)}
  const view=new URLSearchParams(location.search).get('view')
  const [reviewStarted,enableReview] = useState(view==='podium')
  const [review,setReview] = useState(view==='podium')
  
  
  const [scanning,setScanning] = useState(false)
  function open(item){setPage(item); if(['Overview','Reports','Timetable'].includes(item)) reload(); window.scrollTo(0,0)}
  const requestedVideo = new URLSearchParams(window.location.search).get('recording') || ''
  const existingVideo = /^[0-9a-f]{32}$/i.test(requestedVideo) ? requestedVideo : ''
  const [page, setPage] = useState(existingVideo || view==='precision' ? 'Recordings' : ['studio','podium'].includes(view) ? 'Studio' : 'Overview')
  const [status, setStatus] = useState('Checking backend…')
  const [file, setFile] = useState(null)
  const [videoId, setVideoId] = useState(existingVideo)
  const [uploading, setUploading] = useState(false)
  const [message, setMessage] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function checkBackend() {
      try {
        const response = await fetch('/health', {
          signal: controller.signal,
          cache: 'no-store',
        })
        if (!response.ok) throw new Error()

        const health = await response.json()
        setStatus(
          health.status === 'ok' && health.service === 'ClassPulse AI'
            ? 'Backend connected'
            : 'Unexpected backend response'
        )
      } catch {
        if (!controller.signal.aborted) setStatus('Backend connection failed')
      }
    }

    checkBackend()
    return () => controller.abort()
  }, [revision])

  async function uploadVideo(event) {
    event.preventDefault()
    if (!file || uploading) return

    if (file.size === 0) {
      setMessage('Select a non-empty video.')
      return
    }
    setUploading(true)
    setMessage('Uploading…')

    try {
      const response = await new Promise((resolve, reject) => {
        const request = new XMLHttpRequest()
        request.open('POST', `/videos/compatible?size=${file.size}`)
        request.setRequestHeader('Content-Type', 'application/octet-stream')
        request.responseType = 'json'
        request.upload.onprogress = ({loaded}) =>
          setMessage(loaded>=file.size?"Checking video and converting if needed...":`Uploading ${Math.round(100 * loaded / file.size)}%`)
        request.onload = () => resolve(request)
        request.onerror = request.onabort = reject
        request.send(file)
      })
      const result = response.response || {}

      if ([200, 201].includes(response.status) && result.video_id) {
        setVideoId(result.video_id)
        history.replaceState(null,'','?recording='+result.video_id+'')
        setMessage(result.converted?"Converted locally without audio. Verify timing if the source has a variable frame rate.":"Uploaded")
      } else {
        setMessage(
          typeof result.detail === 'string'
            ? result.detail
            : `Upload failed (HTTP ${response.status}).`
        )
      }
    } catch {
      setMessage('Upload could not be confirmed. Check the connection.')
    } finally {
      setUploading(false)
    }
  }

  return (
    <Shell {...{page,open,rows,status,logout,reload}} error={historyError}>
       {(page==='Overview'||page==='Studio')&&<LiveBoard slots={slots}/>}
       {page==='Studio' && <div className="cpSwitch" role="group" aria-label="Monitoring tools">
        <button aria-pressed={!review} onClick={()=>setReview(false)}>Live monitor</button>
        <button aria-pressed={review} onClick={()=>{enableReview(true);setReview(true)}}>Podium Review</button>
      </div>}
      {page==='Studio'&&!review&&<Studio/>}
      <div hidden={page!=='Studio'||!review}>
        {reviewStarted&&<><p>Recorded playback · Select a person to track.</p><PodiumReview active={page==='Studio'&&review}/></>}
      </div>
      {['Overview','Reports'].includes(page) && historyError && <p role="alert">{historyError}</p>}
      {['Overview','Timetable'].includes(page) && scheduleError && <p role="alert">{scheduleError}</p>}
      {page==='Overview' && <Overview {...{rows,slots,open,loading,historyError,scheduleError}}/>}
      {page==='Reports' && <SimulationReports/>}
      {page==='Reports' && <AnalysisJobs/>}
      {page==='Reports' && <RecentRuns/>}
      {page==='Reports' && <ReportList rows={rows} admin/>}
      <div hidden={page !== 'Timetable'}><Timetable {...{slots,setSlots,revision,setScheduleError}}/></div>
      <div hidden={page !== 'Recordings'}>
      <h2>Recording analysis</h2>
      {!videoId&&<p>Upload once for a full scan or Precision Analysis.</p>}
      <section id="recordings" className="upload">
      <form className="cp-file" onSubmit={uploadVideo}>
        <label htmlFor="recording">Video recording</label>
          <input
            id="recording"
            type="file"
            accept="video/*,.mp4,.mkv,.mov,.avi,.webm,.wmv,.m4v,.ts,.mts,.m2ts,.mpeg,.mpg,.flv,.3gp,.ogv"
            disabled={uploading||scanning}
            onChange={(event) => {
              if (!event.target.files.length) return
              history.replaceState(null,'',location.pathname)
              setFile(event.target.files[0])
              setVideoId('')
              setMessage('')
            }}
          />
        <button type="submit" disabled={!file || uploading || Boolean(videoId)}>
          {uploading ? 'Uploading…' : 'Upload video'}
        </button>
      </form>
      {!videoId&&message&&<p role="status">{message}</p>}
      </section>
      {videoId && (
        <div key={videoId}>
          {message.startsWith("Converted")&&<p role="status">{message}</p>}<RecordingSetup videoId={videoId} onScan={setScanning}/>
          {new URLSearchParams(location.search).has('result')&&<details open><summary>Saved zone report</summary>
          <CameraZone videoId={videoId} /><VideoAnalysis videoId={videoId} /></details>}
        </div>
      )}
      
      </div>
    </Shell>
  )
}










