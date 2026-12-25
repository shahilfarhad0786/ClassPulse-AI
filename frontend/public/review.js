'use strict';
const $=id=>document.getElementById(id), run=new URLSearchParams(location.search).get('run');
const api='/classroom/'+run, video=$('movie');
let data,index=0,saving=false,ready=false,failed=false;
const clock=t=>[Math.floor(t/3600),Math.floor(t/60)%60,Math.floor(t)%60].map(v=>String(v).padStart(2,'0')).join(':')+'.'+String(Math.floor(t*100)%100).padStart(2,'0');
const showError=e=>{$('error').textContent=e.message||String(e)};
function addButton(parent,text,handler){
 const el=document.createElement('button');el.textContent=text;el.onclick=handler;parent.append(el);return el;
}
async function getData(opts){
 const res=await fetch(api+'/review',{cache:'no-store',...opts});
 if(!res.ok)throw Error(res.status===401?'Session expired. Sign in again.':'Cannot open this review. Check access and scan status.');
 return res.json();
}
function draw(){
 const metrics=data.metrics;
 $('count').textContent=metrics.scored+' of '+data.points.length+' samples scored';
 $('facts').replaceChildren();
 for(const [k,v] of Object.entries({accuracy:'Accuracy',recall:'Recall',precision:'Precision',specificity:'Specificity',f1:'F1'})){
  const div=document.createElement('div'), b=document.createElement('b');div.textContent=v;b.textContent=metrics[k]==null?'—':metrics[k]+'%';div.append(b);$('facts').append(div);
 }
 $('counts').textContent=metrics.fn+' missed · '+metrics.fp+' false positives · '+data.points.filter(p=>p.label==='unclear').length+' unclear';
 $('samples').replaceChildren();
 data.points.forEach((pt,j)=>{
  const btn=addButton($('samples'),'',()=>choose(j));
  btn.title='Sample '+(j+1)+' · '+clock(pt.time)+' · '+pt.label;btn.setAttribute('aria-label',btn.title);
  btn.className=pt.label+(index===j?' current':'');
 });
 $('prev').disabled=index<=0;$('next').disabled=index>=data.points.length-1;
 $('mark').disabled=saving||!ready||failed||index<0||video.seeking;
}
function seek(sec){
 if(!ready)return;
 video.pause();video.currentTime=Math.max(0,Math.min(video.duration-.001,sec));
}
function choose(j){
 if(saving||!data||j<0||j>=data.points.length)return;
 index=j;
 const pt=data.points[j];
 $('info').textContent='Sample '+(j+1)+' · '+clock(pt.time)+' · '+pt.label+(pt.label==='pending'?'':' · Model '+(pt.predicted==null?'No data':pt.predicted?'YES':'NO'));
 seek(pt.time);draw();
}
function nextPending(){
 if(!data)return;
 for(let k=1;k<=data.points.length;k++){
  const j=(index+k)%data.points.length;
  if(data.points[j].label==='pending'){choose(j);return}
 }
 $('info').textContent='All samples reviewed. Select a sample to revisit it.';index=-1;draw();
}
async function mark(label){
 if(saving||index<0||!ready||failed||video.seeking)return;
 const pt=data.points[index];
 if(!video.paused||Math.abs(video.currentTime-pt.time)>.12){seek(pt.time);$('info').textContent='Returned to '+clock(pt.time)+'. Verify this sample and click again.';return}
 saving=true;draw();
 try{
  data=await getData({method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({index:pt.index,label})});
  saving=false;$('error').textContent='';
  if(label==='pending')choose(index);else nextPending();
 }catch(e){saving=false;showError(e);draw()}
}
$('yes').onclick=()=>mark('present');$('no').onclick=()=>mark('absent');$('unsure').onclick=()=>mark('unclear');$('reset').onclick=()=>mark('pending');
$('prev').onclick=()=>choose(index-1);$('next').onclick=()=>choose(index+1);$('pending').onclick=nextPending;
$('download').onclick=()=>{
 const lines=['sample,frame,seconds,model_prediction,human_label',...data.points.map((p,i)=>[i+1,p.index,p.time,p.predicted==null?'No data':p.predicted?'present':'absent',p.label].join(','))];
 const link=document.createElement('a');link.download='review-'+run.slice(0,8)+'.csv';
 link.href=URL.createObjectURL(new Blob([lines.join('\r\n')],{type:'text/csv'}));link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
async function boot(){
 if(!/^[a-f0-9]{32}$/.test(run))throw Error('Open a completed report first.');
 data=await getData();
 $('title').textContent=data.room+' · Review timeline';
 $('description').textContent=(data.exam?'Invigilator':'Teacher')+' presence · '+data.mode+' · Uniform samples from the saved scan. No new inference.';
 $('back').href='/?recording='+data.video+'&run='+run+'#teacher-run';
 $('download').disabled=false;
 for(const g of data.gaps){
  addButton($('events'),g.period+' · '+g.kind+' · '+clock(g.time)+(g.end!=null?' – '+clock(g.end):''),()=>{
   if(saving||!ready)return;
   index=-1;seek(g.time-3);$('info').textContent='Event at '+clock(g.time)+' · Press play to inspect. Pick a sample to resume labelling.';draw();
  });
 }
 if(!data.gaps.length)$('events').textContent='No matching period events.';
 video.onloadedmetadata=()=>{ready=true;choose(index<0?0:index)};
 video.onseeking=()=>{$('mark').disabled=true};
 video.onseeked=()=>{if(data)draw()};
 video.onerror=()=>{failed=true;draw();showError('Recording unavailable or unsupported by your browser. Use an authorised H.264 MP4 for playback.')};
 video.src=api+'/video';choose(Math.max(0,data.points.findIndex(pt=>pt.label==='pending')));
}
boot().catch(showError);
