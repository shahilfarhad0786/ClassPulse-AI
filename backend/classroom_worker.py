"""Offline V4 classroom recording worker. The video clock drives every decision."""
import csv, hashlib, json, math, os, sys, time, traceback, base64
from pathlib import Path
from datetime import datetime, timedelta

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.monitor import PeriodMonitor
from backend.feed_health import blank_signal
from backend.pipeline import batches
from backend.dual_detector import PRIMARY, SECONDARY, PIN8, cascade
from backend.timetable import ScheduledClass
from backend.confidence import confidence_display

PIN='0ffbd5c25e2ad267ef533157654d78be2fbec01e0239501b48da23d8baaef5c8'
WEIGHTS=ROOT/'models/teacher_v4.pt'

def write(path, value):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value,allow_nan=False),encoding='utf8')
    for i in range(10):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if i==9:raise
            time.sleep(.03)

class Session:
    def __init__(self,slot,origin,gap):
        self.m=PeriodMonitor(slot,origin)
        self.m.tracker.max_gap=timedelta(seconds=gap)
        self.s=slot
        self.gap=gap
        self.prev=None
        self.accounted=None
        self.detected_time=self.covered_time=timedelta()
        self.first_image=self.departure_image=self.tail_image=None
        self.ended=False
        self.pending=False

    @property
    def detected(self):
        return self.detected_time.total_seconds()

    @property
    def covered(self):
        return self.covered_time.total_seconds()

    def finish(self,until):
        if self.ended:return
        self.check_cutoff(min(until,self.s.end),finishing=True)
        self.interval(min(until,self.s.end))
        if until>=self.s.end:
            self.ended=True
        if (self.m.start_status=='Awaiting teacher' and self.prev and
            self.s.start+timedelta(minutes=15)<=min(until,self.s.end) and
            self.covered_time>=timedelta(minutes=15) and self.prev[0]<self.s.start+timedelta(minutes=15)):
            self.m.start_status='Not attended'
            cutoff=self.s.start+timedelta(minutes=15)
            event=self.m.report('Not attended',cutoff,cutoff,[self.s.start,self.prev[0]])
            self.attach(event,self.tail_image,self.save)

    def attach(self,event,last,save):
        shots={'Late start':[last],'Not attended':[self.first_image,last],
               'Ended early':[self.departure_image,last]}[event['status']]
        event['evidence']=[n for x in shots if x is not None and (n:=save(x))]
        event['evidence_seconds']=[x[0] for x in shots if x is not None]

    def interval(self,at):
        if self.prev:
            last,yes=self.prev
            if yes is not None and 0 < (at-last).total_seconds()<=self.gap:
                left=max(last,self.s.start,self.accounted or self.s.start)
                n=max(timedelta(),min(at,self.s.end)-left)
                self.accounted=max(left,min(at,self.s.end))
                self.covered_time+=n
                if yes:self.detected_time+=n

    def check_cutoff(self,at,finishing=False):
        cutoff=self.s.start+timedelta(minutes=15)
        if (self.pending and self.prev and self.prev[0]<cutoff and
                (at>cutoff or (finishing and at==cutoff)) and
                self.m.start_status=='Awaiting teacher'):
            self.m.start_status='No data'

    def observe(self,at,yes,image,save,checking=False):
        if self.ended or at<self.s.start:return
        if self.prev and at<=self.prev[0]:return
        if at>=self.s.end:
            if self.prev:self.finish(at)
            self.ended=True
            return
        self.check_cutoff(at)
        self.interval(at)
        m=self.m
        if self.prev and (at-self.prev[0]).total_seconds()>self.gap:
            if m.start_status=='Awaiting teacher':m.start_status='No data'
            # DepartureTracker invalidates continuity on a timestamp gap.
            self.departure_image=None
        if self.prev is None:
            if at>self.s.start:m.start_status='No data'
            if yes is not None:self.first_image=image()
        # A pending candidate is not a confirmed teacher. It cannot prove an
        # absence at the cutoff, or finish an exit timer.
        if checking and at == self.s.start+timedelta(minutes=15):
            yes=None
        if yes is None:
            m.observe(at,dict(uncertain=True))
            self.departure_image=None
            self.prev=(at,None)
            return
        if m.start_status=='Awaiting teacher' and 900-self.gap<=(at-self.s.start).total_seconds()<=900:
            self.tail_image=image()
            self.save=save
        if self.prev and m.start_status=='Awaiting teacher' and (at-self.s.start).total_seconds()>900 and self.covered>=900 and self.prev[0]<self.s.start+timedelta(minutes=15):
            cutoff=self.s.start+timedelta(minutes=15)
            m.start_status='Not attended'
            self.attach(m.report('Not attended',cutoff,at,[self.s.start,cutoff]),self.tail_image,save)
        if yes or checking:self.departure_image=None
        elif self.prev and self.prev[1]:self.departure_image=image()
        old=len(m.events)
        m.observe(at,{'person_in_zone':checking or yes,'presence_confirmed':yes})
        if len(m.events)>old:
            event=m.events[-1]
            self.attach(event,image(),save)
        self.prev=(at,yes)
        self.pending=checking

    def summary(self,done=False):
        s,m=self.s,self.m
        duration=(s.end-s.start).total_seconds()
        full=self.covered_time==s.end-s.start
        start=m.start_status
        if (done or self.ended) and start=='Awaiting teacher':start='No data'
        end='No data' if done or self.ended else 'In progress'
        returned=[e for e in m.events if e['return_time']]
        # An observed return updates the original alert without deleting it.
        events=list(m.events)
        if m.last_early:
            end='Ended early'
        elif full and (done or self.ended) and any(
            t is not None and t>=s.end-timedelta(minutes=5)
            for t in (m.last_present,m.last_departure)):
            end='Ended on time'
        return dict(room=s.room,period=s.period,teacher=s.assigned_teacher,status=start,
            scheduled_start=s.start.isoformat(),first_confirmed_at=m.first.isoformat() if m.first else None,
            end_assessment=dict(status=end,scheduled_end=s.end.isoformat()),
            presence_summary=dict(detected_seconds=self.detected,
                undetected_seconds=max(0,self.covered-self.detected),
                missing_seconds=max(0,duration-self.covered) if done or self.ended else None,
                undetected_minutes=round(max(0,self.covered-self.detected)/60,3),
                detected_minutes=round(self.detected/60,3),
                missing_minutes=round(max(0,duration-self.covered)/60,3) if done or self.ended else None,
                coverage_percent=round(min(100,100*self.covered/duration),3),
                class_presence_percent=round(100*self.detected/duration,3) if full else None,
                meets_75=self.detected_time*4 >= (s.end-s.start)*3 if full else None),events=events,temporary_gaps=returned)

def detector(sensitive=False):
    from backend.pilot_worker import guard
    sys.addaudithook(guard)
    if hashlib.sha256(WEIGHTS.read_bytes()).hexdigest()!=PIN:raise ValueError('V4 checkpoint mismatch')
    os.environ.update(YOLO_CONFIG_DIR=os.environ.get('CLASSPULSE_TEST_CONFIG') or str(ROOT/'data/teacher_settings'),YOLO_OFFLINE='true',
        YOLO_AUTOINSTALL='false',WANDB_MODE='disabled',DO_NOT_TRACK='1',MPLBACKEND='Agg',
        HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',WANDB_DISABLED='true',OTEL_SDK_DISABLED='true',NO_ALBUMENTATIONS_UPDATE='1')
    import torch
    from ultralytics import YOLO,settings
    flags=('sync','hub','wandb','comet','mlflow','dvc','raytune','clearml','tensorboard','neptune','dvclive')
    settings.update({k:False for k in flags if k in settings and settings[k]})
    if any(settings.get(k) for k in flags):raise ValueError('Remote integrations enabled')
    from backend.compute import select
    model=YOLO(str(WEIGHTS))
    if model.names!={0:'teacher'}:raise ValueError('Expected a teacher detector')
    device=select(torch)
    if sensitive:
        path=ROOT/'models/teacher_v8.pt'
        if hashlib.sha256(path.read_bytes()).hexdigest()!=PIN8:raise ValueError('V8 checkpoint mismatch')
        backup=YOLO(str(path))
        if backup.names!={0:'teacher'}:raise ValueError('Expected teacher-only V8')
        return model,device,backup
    return model,device

def run(folder,config,model,device,secondary=None):
    setup_start=time.monotonic()
    fallback_count=0
    import cv2
    from backend.sources import LocalVideo, ordered
    from backend.frame_layout import Layout
    cv2.setNumThreads(2)
    video=Path(config['video'])
    origin=datetime.fromisoformat(config['origin'])
    mode=config['mode']
    step={'adaptive':2.5,'fast':2.5,'balanced':2,'detailed':1,'full':0,'live':0}[mode]
    cap=cv2.VideoCapture(str(video))
    try:
        fps=cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps<=0:raise ValueError('Invalid frame rate')
        total=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration=total/fps
        layout=Layout(int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    finally:cap.release()
    fit_x,fit_y,fit_w,fit_h=layout.fit()
    seats=[layout.project(box) for box in config.get('seats',[])]
    sessions=[]
    gap = min(3,max(.05,1.6/fps)) if not step else (min(3,1.01+1/fps) if mode=='detailed' else 3)
    for r in config['slots']:
        s=ScheduledClass(r['room'],r['period'],r['assigned_teacher'],datetime.fromisoformat(r['start']),datetime.fromisoformat(r['end']))
        sessions.append(Session(s,origin,gap))
    from backend.exam_tracks import ExamTracks,feature
    continuity=mode in ('detailed','live') and bool(config.get("exam")) and secondary is not None
    tracks=ExamTracks(continuity) if config.get('exam') else None
    teacher=mode in ('adaptive','detailed','live') and not config.get('exam')
    previous_hits={}
    guard=None
    if config.get('auto_seats',True) and mode in ('adaptive','detailed','live'):
        from backend.auto_seats import AutoSeats
        from backend.pilot_worker import person_detector
        guard=AutoSeats(person_detector(device)[0])
    if teacher:
        from backend.teacher_track import TeacherTrack
        from backend.pilot_worker import person_detector
        people=None
        if mode in ('detailed','live'):people=guard.detect if guard else person_detector(device)[0]
        tracks=TeacherTrack(people,seats)
        tracks.guard=guard
    role=None
    if mode in ('adaptive','detailed','live'):
        from backend.role_checks import Role
        role=Role(ROOT,device)
        tracks.role=role
    device_name='CPU'
    if device==0:
        import torch
        device_name=torch.cuda.get_device_name(0)
    started=time.monotonic()
    setup_elapsed=round(started-config.get('_load_started',setup_start),2)
    decode_wait=[0.0]
    def monitored(stream):
        source=iter(stream)
        while True:
            t0=time.monotonic()
            batch=next(source,None)
            decode_wait[0]+=time.monotonic()-t0
            if batch is None:return
            yield batch
    clock=last_update=None
    frame_no=shots=0
    stamp=0
    def save(pair):
        nonlocal shots
        if not config.get('evidence'):return None
        shots+=1
        (folder/f'{shots}.jpg').write_bytes(pair[1])
        return shots
    def publish(done=False):
        elapsed=time.monotonic()-started
        processed=stamp+1/fps
        progress=min(99.99,100*processed/duration) if duration>0 else None
        eta=max(0,duration-processed)*elapsed/processed if processed>2 and duration>0 else None
        write(folder/'status.json',dict(state='complete' if done else 'running',mode=mode,
            pose_state=role.status if role else None,pose_checks=role.checked if role else 0,
            visual_returns=role.rematched if role else 0,behavior_filtered=role.rejected if role else 0,
            auto_seats=bool(guard),seat_zones=len(guard.zones) if guard else 0,seat_filtered=guard.filtered if guard else 0,
            teacher_tracking=teacher,assists=tracks.assists if teacher else 0,exam=bool(config.get('exam')),strict=config.get('strict',False),recoveries=tracks.recovered if tracks else 0,device='GPU' if device==0 else 'CPU',threshold=PRIMARY if secondary is not None else config['threshold'],interval=step,
            secondary_threshold=SECONDARY if secondary is not None else None, fallback_count=fallback_count,
            source_width=layout.width,source_height=layout.height,source_fps=fps,max_gap=gap,inference_batch=batch_size,hardware=device_name,setup_seconds=setup_elapsed,decode_wait_seconds=round(decode_wait[0],2),
            scan_rate=round(processed/elapsed,2) if elapsed>0 and processed>2 else None,
            gpu_retry=config.get('_gpu_retry',False),
            duration=duration,elapsed=round(elapsed,2),frames=frame_no,seconds=round(stamp,3),progress=100 if done else progress,
            eta=0 if done else eta,frame=record,preview=None if done else base64.b64encode(image()[1]).decode(),
            upcoming=[] if done else [r for r in config['slots'] if at<datetime.fromisoformat(r['start'])<origin+timedelta(seconds=duration)],
            sessions=[s.summary(done) for s in sessions if s.s.end>origin and s.s.start<=at],
            room=config['room'],origin=config['origin'],evidence=config.get('evidence',False),speed=config['speed']))
    def stream():
        clip = LocalVideo(video, .5 if mode=='adaptive' else step, teacher or mode=='adaptive')
        for packet in ordered(clip):
            sec,frame = packet.seconds,packet.pixels
            if (folder/'cancel').exists():raise InterruptedError()
            yield sec,layout.prepare(frame)
    source=stream()
    if guard and mode!='live':
        def replay(rest):
            try:
                yield from prefix
                yield from rest
            finally:rest.close()
        prefix=[]
        for sec,img in source:
            if (folder/'cancel').exists():raise InterruptedError()
            prefix.append((sec,img))
            guard.sample(sec,img)
            if sec>=8 or len(prefix)>=20:break
        source=replay(source)
    # Decode the next scan window while the current one is on the GPU.
    # Keep the model batch size independent of the decoder queue.
    from backend.adaptive import WINDOW
    # Live prioritizes first-frame latency over bulk throughput.
    batch_size=WINDOW if mode=='adaptive' else (1 if device=='cpu' or mode=='live' else 6)
    with (folder/'frames.csv').open('w',newline='',encoding='utf8') as f, (folder/'index.txt').open('w',encoding='ascii') as idx, batches(source,batch_size) as stream_batches:
        writer=csv.writer(f)
        writer.writerow(['Index','Video seconds','Time UTC','TEACHER PRESENT','CONFIDENCE SCORE (%)','Colour','X1','Y1','X2','Y2','Track IDs','Track boxes and scores','Detector']+(['Tracking state'] if teacher else []))
        from backend.adaptive import adaptive
        quick=mode=='adaptive' and bool(config.get('exam'))
        empty_reference=None
        def predict_rows(batch):
            nonlocal empty_reference
            if not quick:return scan(batch)
            if device=='cpu' and len(batch)>1:
                return [predict_rows([item])[0] for item in batch]
            # Reuse only a recent negative on a visually static scene. Always
            # compare against the original image to catch gradual movement.
            from backend.adaptive import thumbnail
            result=[([], 'Static skip')] * len(batch)
            ids=[]
            for i,item in enumerate(batch):
                if empty_reference is not None and 0<item[0]-empty_reference[0]<10:
                    delta=cv2.absdiff(thumbnail(item),empty_reference[1])
                    # Ignore sparse compression noise and narrow clock digits.
                    mask=(delta>20).astype('uint8')
                    peak=cv2.boxFilter(mask,cv2.CV_16U,(7,10),normalize=False).max()
                    if peak<18 and delta.mean()<3 and mask.sum()<55:continue
                ids.append(i)
            if ids:
                for i,value in zip(ids,scan([batch[i] for i in ids]),strict=True):
                    result[i]=value
                last=batch[ids[-1]]
                if empty_reference is None or last[0]>empty_reference[0]:
                    empty_reference=None if result[ids[-1]][0] else (last[0],thumbnail(last))
            return result
        def scan(batch):
            if (folder/'cancel').exists():raise InterruptedError()
            if not config.get('exam') and secondary is None:
                from backend.dual_detector import classroom_scan
                return classroom_scan(model,[v for _,v in batch],device,config['threshold'],
                                      seats,teacher and mode in ('detailed','live'))
            return cascade(model,secondary,[v for _,v in batch],device,config['threshold']*(.30 if teacher and mode in ('detailed','live') else 1),bool(config.get('exam')),strict=config.get('strict',False),continuity=continuity,distance=secondary is not None and mode in ('adaptive','detailed','live'),seats=seats)
        for batch,results in adaptive(monitored(stream_batches),predict_rows,mode=='adaptive',PRIMARY if secondary is not None else config['threshold'],quick=quick):
            if (folder/'cancel').exists():raise InterruptedError()

            if role and guard:role.prepare(batch,results)
            for (stamp,frame),(picked,detector_name) in zip(batch,results,strict=True):
                fallback_count+=int('V8' in detector_name)
                if (folder/'cancel').exists():raise InterruptedError()
                if clock is None:clock=time.monotonic()-stamp/config['speed']
                if mode=='live':
                    due=clock+stamp/config['speed']
                    while time.monotonic()<due:
                        if (folder/'cancel').exists():raise InterruptedError()
                        time.sleep(max(0,min(.1,due-time.monotonic())))
                frame_no+=1
                at=origin+timedelta(seconds=stamp)
                lost=blank_signal(frame[fit_y:fit_y+fit_h,fit_x:fit_x+fit_w])
                if lost:
                    picked=[]
                    previous_hits={}
                    if teacher:
                        tracks.last=tracks.pending=None
                        tracks.state='No signal'
                if role and not lost:role.begin(stamp,frame,picked if guard else [])
                if guard and not lost:
                    guard.sample(stamp,frame)
                    if not teacher:
                        picked=[r for r in picked if not role.filter(guard,r[:4],feature(frame,r[:4]))]
                if quick and guard:
                    # Reject weak, wide seated proposals unless clipped by a frame edge.
                    picked=[r for r in picked if r[4]>=.4 or r[3]>.97 or r[1]<.03
                            or (r[3]-r[1])*540 >= 1.15*(r[2]-r[0])*960]
                scores=[r[-1] for r in picked]
                boxes=[r[:4] for r in picked]
                ids=[]
                details=[]
                if tracks and not lost:
                    if teacher:
                        hits,detector_name=tracks.update(stamp,frame,picked,config['threshold'])
                    else:
                        hits=tracks.update(stamp,[(c,b,feature(frame,b)) for c,b in zip(scores,boxes)],PRIMARY if secondary is not None else config['threshold'])
                        if mode in ('adaptive','detailed','live'):
                            from backend.exam_tracks import corroborate
                            hits,previous_hits=corroborate(hits,previous_hits,stamp)
                    if continuity and hits and detector_name=='V4+V8':
                        detector_name='V4 weak match'
                    if guard:guard.observe(stamp,hits)
                    if role and not detector_name.startswith('SSDLite'):
                        role.remember(hits,max(.25,config['threshold']))
                    ids=[i for i,_ in hits]
                    scores=[a[0] for _,a in hits]
                    details=[[i,round(a[0],4),*[round(v,5) for v in a[1]]] for i,a in hits]
                yes=bool(scores)
                if lost or (teacher and not yes and tracks.state=='Ambiguous'):
                    yes=None
                box=[round(v,6) for v in boxes[scores.index(max(scores))]] if yes and not tracks else (details[0][2:] if details else [])
                disp=confidence_display(scores)
                record=dict(tracking_state=tracks.state if teacher else None,index=frame_no,at=at.isoformat(),track_ids=ids,detector=detector_name,present='No data' if yes is None else 'YES' if yes else 'NO',box=box,**disp)
                if frame_no%100==1:print(f.tell(),file=idx)
                original_details=[[i,score,*layout.original(coords)] for i,score,*coords in details]
                writer.writerow([frame_no,round(stamp,6),record['at'],record['present'],disp['text'].rstrip('%'),disp['colour'] or 'N/A',*(layout.original(box) or ['']*4),' '.join(map(str,ids)),json.dumps(original_details),detector_name]+([tracks.state] if teacher else []))
                cached=[]
                def image():
                    if not cached:
                        img=frame.copy()
                        for candidate in (details or ([[0,0,*box]] if box else [])):
                            box_coords=candidate[2:]
                            x,y,u,v=[round(z*scale) for z,scale in zip(box_coords,[960,540,960,540])]
                            cv2.rectangle(img,(x,y),(u,v),(70,218,255),3)
                            if candidate[0]:cv2.putText(img,'#'+str(candidate[0]),(x,max(45,y)),0,.6,(70,218,255),2)
                        cv2.rectangle(img,(0,0),(390,34),(42,35,28),-1)
                        cv2.putText(img,f"{stamp:.2f}s   {detector_name if teacher else 'Teacher'} {record['present']}   {disp['text']}",(8,23),0,.6,(255,255,255),1,cv2.LINE_AA)
                        ok,data=cv2.imencode('.jpg',img,[cv2.IMWRITE_JPEG_QUALITY,78])
                        if not ok:raise ValueError('Could not save evidence')
                        cached.append((round(stamp,4),data.tobytes()))
                    return cached[0]
                events=sum(len(s.m.events) for s in sessions)
                returns=sum(bool(s.m.last_early and s.m.last_early["return_time"]) for s in sessions)
                checking=teacher and tracks.state=='Checking'
                for s in sessions:s.observe(at,yes,image,save,checking)
                if returns!=sum(bool(s.m.last_early and s.m.last_early["return_time"]) for s in sessions) or last_update is None or time.monotonic()-last_update>(.16 if mode=='live' else .7) or events!=sum(len(s.m.events) for s in sessions):
                    f.flush()
                    publish()
                    last_update=time.monotonic()
    if not frame_no:raise ValueError('No frames decoded')
    if not step and total>0 and frame_no<total-1 and duration-stamp>max(.25,3/fps):raise ValueError('Recording stopped before its declared end. Check MP4 integrity.')
    until=at+timedelta(seconds=1/fps)
    if 0<duration-stamp<=(3 if step else min(.25,3/fps)):
        until=origin+timedelta(seconds=duration)
    for s in sessions:s.finish(until)
    publish(True)

if __name__=='__main__':
    folder=Path(sys.argv[1])
    config={}
    try:
        config=json.loads((folder/'request.json').read_text(encoding='utf8'))
        config['_load_started']=time.monotonic()
        models=detector(config.get('sensitive',False))
        try:
            run(folder,config,*models)
        except RuntimeError as exc:
            if models[1]!=0 or not any(t in str(exc).lower() for t in ('cuda','cudnn','cublas','gpu')):raise
            print('GPU failed. Restarting recording on CPU.',flush=True)
            config['_gpu_retry']=True
            del models
            from ultralytics import YOLO
            backup=YOLO(str(ROOT/'models/teacher_v8.pt')) if config.get('sensitive') else None
            run(folder,config,YOLO(str(WEIGHTS)),'cpu',backup)
    except InterruptedError:
        write(folder/'status.json',{'state':'cancelled'})
    except Exception as e:
        traceback.print_exc()
        write(folder/'status.json',{'state':'failed','error':str(e)[:300],
              'room':config.get('room'),'mode':config.get('mode'),'exam':config.get('exam'),
              'secondary_threshold':SECONDARY if config.get('sensitive') else None})
        sys.exit(1)

