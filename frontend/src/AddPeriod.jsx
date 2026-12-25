import {useState} from 'react'

export default function AddPeriod({data,report,onSaved}){
 const [busy,setBusy]=useState(false),[error,setError]=useState('')
 const date=new Date(report.origin+19800000).toISOString().slice(0,10)
 async function save(event){
   event.preventDefault()
   if(busy)return
   const form=event.currentTarget
   const values=Object.fromEntries(new FormData(form))
   const {day,start:from,end:to,...labels}=values
   const start=day+'T'+from+'+05:30',end=day+'T'+to+'+05:30'
   if(!(Date.parse(end)>Date.parse(start)))return setError('End must be after start.')
   if(Date.parse(end)<=report.origin||Date.parse(start)>=report.origin+report.all.to*1000)return setError('Choose a class that overlaps this recording.')
   setError('')
   setBusy(true)
   try{
     const response=await fetch('/timetable',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...labels,room:data.room,start,end})})
     if(!response.ok){
       setError(response.status===409?'This class overlaps another class in this room.':response.status===403?'You need permission to edit the timetable.':'Could not save. Check the time and names.')
       return
     }
     form.reset()
     form.closest('details').open=false
     onSaved()
   }catch{setError('Could not reach ClassPulse. Check the timetable before retrying.')}
   finally{setBusy(false)}
 }
 return <details className="cr-add"><summary>Add period</summary>
   <p>{data.room} · {date} · IST</p>
   <form onSubmit={save}>
    <label>Period<input required maxLength={100} name="period" placeholder="e.g. P1"/></label>
    <label>Assigned {data.exam?'invigilator':'teacher'}<input required maxLength={100} name="assigned_teacher"/></label>
    <label>Date<input required type="date" name="day" defaultValue={date}/></label>
    <label>Start (IST)<input required type="time" step="1" name="start"/></label>
    <label>End (IST)<input required type="time" step="1" name="end"/></label>
    {error&&<p role="alert">{error}</p>}
    <button disabled={busy}>{busy?'Saving...':'Save and update report'}</button>
   </form>
 </details>
}
