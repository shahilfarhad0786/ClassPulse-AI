import SignIn from './SignIn.jsx'
async function logout(){
 const r=await fetch('/session/logout',{method:'POST',headers:{'X-ClassPulse':'session'}})
 if(r.ok) location.reload()
}
import { ReportList } from './Overview.jsx'
import { useEffect, useState } from 'react'
import App from './App.jsx'

export default function StaffWorkspace() {
  const [account,setAccount] = useState(null)
  const [rows,setRows] = useState([])
  const [message,setMessage] = useState('')
  const [loading,setLoading] = useState(true)
  async function refresh() {
    try {
      const r = await fetch('/history')
      if (!r.ok) throw new Error()
      setRows(await r.json())
      setMessage('')
    } catch {setMessage('Could not load reports.')} finally {setLoading(false)}
  }
  useEffect(()=>{
    const c=new AbortController()
    fetch('/account',{signal:c.signal,cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()})
    .then(a=>{setAccount(a);refresh()}).catch(()=>{if(!c.signal.aborted)setLoading(false)})
    return ()=>c.abort()
  },[])
  useEffect(()=>{
    if(!account) return
    const timer=setInterval(()=>{if(document.visibilityState==='visible')refresh()},30000)
    return ()=>clearInterval(timer)
  },[account])
  if(!account) return loading ? <main className="gate">Connecting to ClassPulse...</main> : <SignIn onLogin={a=>{setAccount(a);refresh()}}/>
  if (account.role === 'admin') return <App rows={rows} refresh={refresh} loading={loading} historyError={message} logout={logout}/>
  return <main className="gate"><header><strong>ClassPulse AI</strong><span>Reviewer</span></header><h1>{account.room}</h1>
    <button onClick={logout}>Sign out</button> <button onClick={refresh}>Refresh reports</button><p role="status">{message}</p><ReportList rows={rows}/></main>
}
