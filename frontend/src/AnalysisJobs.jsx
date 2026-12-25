import { useEffect, useState } from 'react'

export default function AnalysisJobs() {
  const [jobs, setJobs] = useState([])
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    let timer
    async function refresh() {
      try {
        const response = await fetch('/analysis-jobs', {signal:controller.signal, cache:'no-store'})
        if (!response.ok) throw new Error()
        setJobs(await response.json())
        setError('')
      } catch {
        if (!controller.signal.aborted) setError('Could not check background analyses.')
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(refresh, 3500)
      }
    }
    refresh()
    return () => {controller.abort(); clearTimeout(timer)}
  }, [])
  if (!jobs.length && !error) return null
  return <section><h2>Background analyses</h2>
    {error && <p role="status">{error}</p>}
    {jobs.map(job => <div className="activity" key={job.video_id}>
      <div><strong>{job.room || 'Recording'} · {job.video_id.slice(0,8)}</strong>
        <small>{job.state}{job.speed > 0 && ' / ' + job.speed + 'x playback speed'}{typeof job.processed_seconds === 'number' && ` · processed ${Math.floor(job.processed_seconds/60)}m ${Math.floor(job.processed_seconds%60)}s of footage`}{job.error && ` · ${job.error}`}</small></div>
      <a href={`?recording=${job.video_id}${job.state==='complete' ? '&result=1' : ''}`}>{job.state==='complete' ? 'View result' : 'Open recording'}</a>
    </div>)}
  </section>
}
