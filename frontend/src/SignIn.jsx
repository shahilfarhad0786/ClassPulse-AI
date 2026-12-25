import {useState} from 'react'
import './sign.css'
export default function SignIn({onLogin}){
 const [visible,show]=useState(false),[error,report]=useState(''),[working,setBusy]=useState(false)
 async function submit(event){
   event.preventDefault()
   const fields=new FormData(event.currentTarget)
   setBusy(true);report('')
   try{
     const res=await fetch('/session/login',{method:'POST',headers:{'Content-Type':'application/json','X-ClassPulse':'session'},body:JSON.stringify(Object.fromEntries(fields))})
     if(!res.ok){report(res.status===401?'Username or password is incorrect.':'Sign-in failed. Check your local server.');return}
     onLogin(await res.json())
   }catch{report('Cannot connect. Run Start_Exam.cmd.')}
   finally{setBusy(false)}
 }
 return <main className="signin"><section>
 <div className="brand"><span className="cpLogo"><img src="/classpulse.webp" alt=""/></span>ClassPulse AI</div>
 <h1>Staff sign in</h1>
 <form onSubmit={submit}>
 <label htmlFor="uname">Username</label><input id="uname" autoComplete="username" name="name" defaultValue="admin" required/>
 <label htmlFor="pass">Password</label><div className="pw"><input id="pass" name="password" autoComplete="current-password" type={visible?'text':'password'} required/>
 <button type="button" aria-pressed={visible} onClick={()=>show(!visible)}>{visible?'Hide':'Show'}</button></div>
 <p role="alert">{error}</p>
 <button className="go" disabled={working}>{working?'Signing in…':'Sign in'}</button>
 </form><small>Forgot your password? Run Reset_Admin.cmd locally.</small>
 </section></main>
}
