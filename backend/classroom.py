"""Authenticated classroom runs. Each run keeps its own evidence and frame table."""
import json, os, subprocess, sys, threading
from pathlib import Path
from uuid import UUID, uuid4
from typing import Literal
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel,Field
from .database import get_recording
from .timetable_csv import load_timetable
from .uploads import UPLOAD_DIR
from .classroom_worker import write
from . import staff

router=APIRouter()
STORE=UPLOAD_DIR.parent/'classroom'
lock=threading.Lock()
active=None
# The batch slot remains exclusive. Simulated live streams use independent
# workers and a separate, bounded set of room reservations.
live_rooms={}
latest_live={}
def is_running(folder):
    with lock:return active==folder or folder in live_rooms.values()

def release(folder,job_lock):
    global active
    with lock:
        if active==folder:active=None
        for key,path in list(live_rooms.items()):
            if path==folder:del live_rooms[key]
    if job_lock is not None:job_lock.release()

@router.get('/live-board')
def live_board():
    with lock: feeds=list(latest_live.values())
    rows=[]
    for folder in feeds:
        try:
            state=read(folder/'status.json')
            cfg=read(folder/'request.json')
        except (FileNotFoundError,ValueError):continue
        rows.append(dict(run=folder.name,room=cfg['room'],video=cfg['id'],
                         **{k:state.get(k) for k in ('state','seconds','device','sessions','upcoming','frame','error','speed')}))
    return JSONResponse(rows,headers={'Cache-Control':'no-store'})

class Options(BaseModel):
    mode: Literal['adaptive','fast','balanced','detailed','full','live']='full'
    speed: Literal[1,2,5,10]=1
    threshold: float=Field(default=.25,ge=.05,le=.95)
    exam: bool=False
    sensitive: bool=False
    strict: bool=False
    evidence: bool=False
    reuse: bool=True
    auto_seats: bool=True
    seats: list[list[float]]=Field(default_factory=list,max_length=8)

    def model_post_init(self,context):
        if not self.exam and 'threshold' not in self.model_fields_set:
            self.threshold=.10
        for box in self.seats:
            if len(box)!=4:raise ValueError('Invalid seat area')
            x,y,r,b=box
            if not (0<=x<r<=1 and 0<=y<b<=1):raise ValueError('Invalid seat area')

def read(path):
    return json.loads(path.read_text(encoding='utf8'))

def execute(folder,job_lock):
    global active
    try:
        with (folder/'worker.log').open('wb') as log:
            child=subprocess.Popen([sys.executable,'-I','-B',str(Path(__file__).with_name('classroom_worker.py')),str(folder)],
                stdout=log,stderr=log,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            child.wait()
        status=read(folder/'status.json')
        if status['state']=='complete':
            cfg=read(folder/'request.json')
            for i,s in enumerate(status['sessions']):
                s.update(classroom_run=folder.name,recording_id=cfg['id'],mode=cfg['mode'])
                staff.save_history(folder.name+'-'+str(i),cfg['room'],s)
        elif status['state'] not in ('failed','cancelled'):
            raise RuntimeError('Worker stopped')
    except Exception:
        import traceback
        traceback.print_exc()
        if read(folder/'status.json')['state']!='complete':
            write(folder/'status.json',dict(state='failed',error='Worker stopped. Check the local worker log.'))
    finally:
        release(folder,job_lock)

@router.post('/videos/{video_id}/classroom')
def start(video_id:UUID,options:Options):
    global active
    from .main import timetable_path,analysis_lock
    if options.strict and not options.sensitive:
        raise HTTPException(422,'Reduce false alarms requires Recheck missed frames.')
    if options.sensitive and not options.exam:raise HTTPException(422,'Dual detection requires Exam hall.')
    path=UPLOAD_DIR/(video_id.hex+'.mp4')
    if not path.is_file():raise HTTPException(404,'Upload an MP4 first.')
    recording=get_recording(video_id.hex)
    if not recording:raise HTTPException(422,'Save the room and recording start time first.')
    room,origin=recording
    try:
        slots=sorted([x for x in load_timetable(timetable_path()) if x.room.casefold()==room.casefold() and x.end>origin],key=lambda x:x.start)
    except (OSError,ValueError):
        raise HTTPException(422,'Check the timetable file.')
    if any(a.end>b.start for a,b in zip(slots,slots[1:])):raise HTTPException(422,'Overlapping periods in timetable.')
    folder=STORE/uuid4().hex
    job_lock=None
    if options.mode=='live':
        with lock:
            if room.casefold() in live_rooms:raise HTTPException(409,'A replay is already running in this room.')
            if len(live_rooms)>=2:raise HTTPException(409,'Two live rooms are running. Stop one before starting another.')
            live_rooms[room.casefold()]=folder
    else:
        if not analysis_lock.acquire(False):raise HTTPException(409,'Another analysis is running. Wait or stop the current run.')
        job_lock=analysis_lock
    try:
        schedule=[dict(room=x.room,period=x.period,assigned_teacher=x.assigned_teacher,start=x.start.isoformat(),end=x.end.isoformat()) for x in slots]
        stat=path.stat()
        cfg=dict(id=video_id.hex,video=str(path),origin=origin.isoformat(),room=room,slots=schedule,
                 revision=('classroom-time10' if not options.exam else
                           'role-time11' if options.mode in ('adaptive','detailed') else 'exam-time10'),source_size=stat.st_size,modified=stat.st_mtime_ns,**options.model_dump(exclude={'reuse'}))
        if options.reuse and not options.evidence and options.mode!='live':
            for prior in STORE.glob('*/request.json'):
                try:
                    if read(prior)!=cfg:continue
                    p=prior.parent
                    if not all((p/name).is_file() for name in ('frames.csv','index.txt')):continue
                    if read(p/'status.json')['state']=='complete':
                        analysis_lock.release()
                        return dict(run=p.name,slots=len(slots),reused=True)
                except (OSError,ValueError,KeyError):
                    continue
        folder.mkdir(parents=True)
        write(folder/'request.json',cfg)
        write(folder/'status.json',dict(state='starting',mode=options.mode))
        with lock:
            if options.mode=='live':latest_live[room.casefold()]=folder
            else:active=folder
        threading.Thread(target=execute,args=(folder,job_lock),daemon=True).start()
    except Exception:
        release(folder,job_lock)
        raise
    return dict(run=folder.name,slots=len(slots))

@router.get('/classroom')
def jobs():
    result=[]
    for path in sorted(STORE.glob('*/request.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:25]:
        cfg=read(path)
        status=path.with_name('status.json')
        if not status.exists():continue
        row=read(status)
        state=row['state']
        if state in ('running','starting') and not is_running(path.parent):state='interrupted'
        result.append(dict(run=path.parent.name,video=cfg['id'],room=cfg['room'],mode=cfg['mode'],state=state,progress=row.get('progress')))
    return result

def folder_for(run):
    p=STORE/run.hex
    if not (p/'status.json').exists():raise HTTPException(404,'Run unavailable.')
    return p

@router.get('/classroom/{run}')
def status(run:UUID, faces:bool=False):
    p=folder_for(run)
    state=read(p/'status.json')
    if state['state'] in ('running','starting') and not is_running(p):state['state']='interrupted'
    if faces and state.get('preview'):
        from .preview_faces import protect
        protect(state)
    return JSONResponse(state,headers={'Cache-Control':'no-store'})

@router.post('/classroom/{run}/stop')
def stop(run:UUID):
    p=folder_for(run)
    if is_running(p):(p/'cancel').touch()
    return {'ok':True}

@router.get('/classroom/{run}/frames')
def frames(run:UUID):
    p=folder_for(run)
    if read(p/'status.json')['state']!='complete':raise HTTPException(409,'Run incomplete.')
    return FileResponse(p/'frames.csv',filename='ClassPulse-'+run.hex[:8]+'.csv',media_type='text/csv',headers={'Cache-Control':'no-store'})

@router.get('/classroom/{run}/evidence/{number}')
def evidence(run:UUID,number:int):
    p=folder_for(run)/f'{number}.jpg'
    if not p.is_file():raise HTTPException(404,'Frame unavailable.')
    return FileResponse(p,media_type='image/jpeg',headers={'Cache-Control':'no-store'})

def shutdown():
    with lock:
        if active:(active/'cancel').touch()
        for p in live_rooms.values():
            if p.exists():(p/'cancel').touch()


@router.get('/classroom/{run}/page/{page}')
def page(run:UUID,page:int):
    import csv,itertools
    p=folder_for(run)
    if read(p/'status.json')['state']!='complete':raise HTTPException(409,'Run incomplete.')
    offsets=(p/'index.txt').read_text().splitlines()
    if not 0<=page<len(offsets):raise HTTPException(404,'Page unavailable.')
    with (p/'frames.csv').open(encoding='utf8',newline='') as f:
        f.seek(int(offsets[page]))
        return list(itertools.islice(csv.reader(f),100))

@router.get('/classroom/{run}/workbook')
def export_workbook(run:UUID):
    from .workbook import workbook
    from fastapi import Response
    data=read(folder_for(run)/'status.json')
    if data['state']!='complete':raise HTTPException(409,'Run incomplete.')
    return Response(workbook(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition':'attachment; filename=ClassPulse-'+run.hex[:8]+'.xlsx','Cache-Control':'no-store'})

class AuditLabel(BaseModel):
    index:int=Field(ge=1)
    label:Literal['present','absent','unclear','pending']

audit_lock=threading.Lock()

def completed(run):
    p=folder_for(run)
    state=read(p/'status.json')
    if state['state']!='complete': raise HTTPException(409,'Wait for the scan to finish.')
    return p,state,read(p/'request.json')

@router.get('/classroom/{run}/video')
def local_video(run:UUID):
    p,_,cfg=completed(run)
    media=UPLOAD_DIR/(UUID(cfg['id']).hex+'.mp4')
    if not media.is_file():raise HTTPException(404,'Recording no longer on disk.')
    if 'modified' in cfg and (media.stat().st_mtime_ns!=cfg['modified'] or media.stat().st_size!=cfg['source_size']):
        raise HTTPException(409,'Recording changed. Start a fresh scan.')
    return FileResponse(media,media_type='video/mp4',headers={'Cache-Control':'private, no-store'})

def audit_indices(n):
    # Fixed midpoint in each equal-sized frame stratum. Predictions never select the sample.
    count=min(n,100)
    return [1+(2*i+1)*n//(2*count) for i in range(count)]

def audit_stats(points):
    tp=fp=tn=fn=0
    for point in points:
        truth=point['label']
        if truth not in ('present','absent') or point['predicted'] is None:continue
        if truth=='present':
            if point['predicted']:tp+=1
            else:fn+=1
        elif point['predicted']:fp+=1
        else:tn+=1
    def pct(a,b):
        return round(a*100/b,2) if b else None
    n=tp+fp+tn+fn
    return dict(scored=n,accuracy=pct(tp+tn,n),precision=pct(tp,tp+fp),recall=pct(tp,tp+fn),
                specificity=pct(tn,tn+fp),f1=pct(2*tp,2*tp+fp+fn),tp=tp,fp=fp,tn=tn,fn=fn)

def audit_payload(p,state,cfg):
    import csv
    labels=read(p/'labels.json') if (p/'labels.json').exists() else {}
    samples=p/'audit_samples.json'
    if samples.is_file():
        points=read(samples)
    else:
        indices=set(audit_indices(state['frames']))
        points=[]
        with (p/'frames.csv').open(encoding='utf8',newline='') as stream:
            for row in csv.DictReader(stream):
                i=int(row['Index'])
                if i in indices:
                    points.append(dict(index=i,time=float(row['Video seconds']),predicted={'YES':True,'NO':False}.get(row['TEACHER PRESENT'])))
        if len(points)!=len(indices):raise HTTPException(409,'Incomplete frame table.')
        write(samples,points)
    for pt in points:pt['label']=labels.get(str(pt['index']),'pending')
    from datetime import datetime
    origin=datetime.fromisoformat(cfg['origin'])
    gaps=[]
    for s in state['sessions']:
        # Older runs stored returned events only in temporary_gaps.
        for e in s.get('events',[])+[g for g in s.get('temporary_gaps',[]) if g not in s.get('events',[])]:
            stamp=e.get('actual') or e['confirmed_at']
            offset=(datetime.fromisoformat(stamp)-origin).total_seconds()
            finish=(datetime.fromisoformat(e['return_time'])-origin).total_seconds() if e.get('return_time') else None
            gaps.append(dict(time=max(0,offset),period=s['period'],end=finish,kind='Temporary gap' if finish is not None else e['status']))
    return dict(video=cfg['id'],room=cfg['room'],exam=cfg.get('exam',False),mode=cfg['mode'],
                points=points,metrics=audit_stats(points),gaps=sorted(gaps,key=lambda g:g['time']))

@router.get('/classroom/{run}/review')
def review(run:UUID):
    with audit_lock:
        return audit_payload(*completed(run))

@router.put('/classroom/{run}/review')
def mark(run:UUID,item:AuditLabel):
    with audit_lock:
        p,state,cfg=completed(run)
        if item.index not in audit_indices(state['frames']):raise HTTPException(422,'Choose a review point.')
        labels=read(p/'labels.json') if (p/'labels.json').exists() else {}
        labels[str(item.index)]=item.label
        write(p/'labels.json',labels)
        return audit_payload(p,state,cfg)
