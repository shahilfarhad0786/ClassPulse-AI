'use strict';
const $ = id => document.getElementById(id);
const rooms = document.querySelectorAll('[data-room]');
const pad = n => String(n).padStart(2,'0');
const clock = t => '09:' + pad(Math.floor(t/60)) + ':' + pad(t%60);
const duration = t => Math.floor(t/60) + 'm ' + pad(t%60) + 's';
let room = 0, cursor = 1200, rate = 60, playing = false, previous = 0, frame = 0;
const selected = () => cases[2*room + Number($('gap').checked)];
let lastList = '';

function details(trace, t) {
  const state = trace.segments.find(([a,b]) => a<=t && t<b)?.[2];
  const total = flag => trace.segments.reduce((sum,[a,b,value]) =>
    sum + (value===flag ? Math.max(0,Math.min(t,b)-a) : 0),0);
  const missing = total(null);
  const covered = t-missing;
  const [,start,end] = trace.milestones.filter(([s]) => s<=t).at(-1);
  const events = [];
  for (const [a,b,value] of trace.segments) {
    if(value===null){
      events.push([a,'Camera offline','No observations available','gray']);
      events.push([b,'Coverage restored','The gap stays unknown','green']);
    }
    if(value===true && a===trace.segments.find(x=>x[2]===true)[0]){
      if(start==='Started on time') events.push([a,'On-time arrival','Within the 5-minute window','green']);
      if(start==='No data') events.push([a,'Teacher detected','Arrival time is uncertain','green']);
    }
  }
  for(const [name,actual,confirmed,back] of trace.events){
    events.push([confirmed,name==='Ended early'?'Early departure':name,
      name==='Ended early'?'Left at '+clock(actual)+' · Confirmed after 10s':'7 minutes after class started','orange']);
    if(back!==null) events.push([back,'Teacher returned','Original alert updated','green']);
  }
  if(t===1800) events.push([1800,'Period complete','Final report available','gray']);
  const verdict = missing ? 'No data' : t<1800 ? 'In progress' : trace.qualifies ? 'Met' : 'Below target';
  const reason = missing ? duration(missing)+' missing. Unobserved time cannot be counted as absence.' :
    t<1800 ? 'A full period needs 22m 30s of detected presence. The final decision waits until 09:30.' :
    trace.percent.toFixed(1)+'% detected. The threshold is 22m 30s with complete coverage.';
  return {state,covered,missing,start,end,detected:total(true),verdict,reason,
    events:events.filter(([s])=>s<=t).sort((a,b)=>a[0]-b[0])};
}

function render() {
  const c=selected(), t=Math.floor(cursor), d=details(c,t);
  const lost=d.state===null;
  $('state').textContent=t===1800?'Period complete':lost?'No data':d.state?'Teacher detected':'No teacher detected';
  $('state').className='badge '+(d.state?'green':lost||t===1800?'gray':'orange');
  $('beacon').hidden=!d.state;
  $('person').hidden=!(t===1800 ? c.segments.at(-1)[2] : d.state);
  $('lost').hidden=!lost;
  $('clock').textContent=clock(t);
  $('feed').textContent=c.room+' · '+(lost?'Offline':t===1800?'Finished':'Online');
  $('seek').value=t;
  $('seek').setAttribute('aria-valuetext',clock(t));
  $('det').textContent=duration(d.detected);
  $('cov').textContent=t?(100*d.covered/t).toFixed(1).replace(/\.0$/,'')+'%':'—';
  $('target').textContent=d.verdict;
  $('target').className=d.verdict==='Met'?'green':d.verdict==='Below target'?'orange':'gray';
  $('why').textContent=d.reason;
  $('finish').textContent=t===1800?'Restart ↺':'Jump to end →';
  $('play').textContent=playing?'Ⅱ  Pause':t===1800?'↻  Replay':'▶  Play';
  $('save').textContent='↓  Download '+(t===1800?'final':'current')+' report';
  const list=JSON.stringify(d.events);
  if(list!==lastList){
    lastList=list;
    $('events').replaceChildren();
    if(!d.events.length) $('events').textContent='Waiting for the first event.';
    for(const [s,title,note,color] of d.events){
      const b=document.createElement('button');
      b.innerHTML='<i class="'+color+'"></i><span><b>'+title+'</b><small>'+note+'</small></span><time>'+clock(s)+'</time>';
      b.onclick=()=>seek(s);
      $('events').append(b);
    }
  }
}

function refresh(){
  rooms.forEach((el,i)=>el.setAttribute('aria-pressed',String(i===room)));
  $('bars').innerHTML=selected().segments.map(([a,b,x])=>'<i class="'+(x===null?'gray':x?'green':'orange')+'" style="flex:'+(b-a)+'"></i>').join('');
  render();
}
function seek(t) {
  playing=false;
  cancelAnimationFrame(frame);
  cursor=t;
  render();
}
function advance(now) {
  cursor=Math.min(1800,cursor+(now-previous)*rate/1000);
  previous=now;
  if(cursor>=1800) playing=false;
  if(playing) frame=requestAnimationFrame(advance);
  render();
}
$('seek').oninput=e=>seek(+e.target.value);
$('finish').onclick=()=>seek(cursor===1800?0:1800);
$('play').onclick=()=>{
  if(playing) return seek(Math.floor(cursor));
  if(cursor===1800) cursor=0;
  playing=true;
  previous=performance.now();
  frame=requestAnimationFrame(advance);
  render();
};
$('speed').onclick=()=>{
  rate=({60:120,120:1,1:10,10:60})[rate];
  $('speed').textContent=rate+'×';
};
rooms.forEach((el,i)=>el.onclick=()=>{room=i;refresh()});
$('gap').onchange=refresh;
$('how').onclick=()=>{seek(Math.floor(cursor));$('info').showModal()};
$('info').onclick=e=>{if(e.target===$('info'))$('info').close()};
$('save').onclick=()=>{
  const t=Math.floor(cursor), c=selected(), d=details(c,t);
  const rows=['ClassPulse AI | Synthetic classroom replay', c.room+' | 09:00 to 09:30',
    'Observed through '+clock(t), 'Arrival · '+d.start,'Departure · '+d.end,
    'Detected · '+duration(d.detected),'Coverage · '+duration(d.covered),
    'Missing · '+duration(d.missing),'75% rule · '+d.verdict,d.reason,'',
    ...d.events.map(([s,title,note])=>clock(s)+' | '+title+' | '+note),'',
    'Simulated teacher presence. For demonstration only.'];
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([rows.join('\r\n')],{type:'text/plain;charset=utf-8'}));
  link.download='ClassPulse-'+c.room.replace(' ','-')+'-'+t+'s.txt';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
refresh();
const sections = [...document.querySelectorAll('nav a')];
function highlight(){
  let selected=sections[0];
  for(const link of sections.slice(1)){
    if($(link.hash.slice(1)).getBoundingClientRect().top<=window.innerHeight*.29) selected=link;
  }
  if(innerHeight+scrollY>=document.documentElement.scrollHeight-2) selected=sections.at(-1);
  for(const item of sections){
    if(item===selected) item.setAttribute('aria-current','location');
    else item.removeAttribute('aria-current');
  }
}
function menu(open){
  $('links').classList.toggle('open',open);
  $('menu').setAttribute('aria-expanded',String(open));
}
$('menu').onclick=()=>menu(!$('links').classList.contains('open'));
document.addEventListener('click',e=>{if(!e.target.closest('#menu'))menu(false)});
document.addEventListener('keydown',e=>{if(e.key==='Escape')menu(false)});
addEventListener('scroll',highlight,{passive:true});
addEventListener('resize',highlight);
highlight();
