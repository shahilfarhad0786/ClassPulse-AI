"""Local-only frame tracking for selected intervals. Keep uncertain time separate."""
import sys,os,json,csv,math,shutil,tempfile,traceback,hashlib,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if __name__=='__main__':
    os.environ.update(YOLO_OFFLINE='true',YOLO_AUTOINSTALL='false',DO_NOT_TRACK='1',HF_HUB_OFFLINE='1',OTEL_SDK_DISABLED='true')
    from backend.pilot_worker import guard
    sys.addaudithook(guard)
import cv2,numpy as np
from backend.samengine import engine,track
from backend.classroom_worker import detector,write
from backend.dual_detector import infer

def read_frames(path,start,length):
    cap=cv2.VideoCapture(str(path),cv2.CAP_FFMPEG)
    try:
        if not cap.isOpened():raise ValueError('Cannot decode the recording.')
        fps=cap.get(5)
        if not 1<=fps<=120:raise ValueError('Invalid video rate.')
        if start>=4:cap.set(0,(start-3)*1000)
        last=-1
        while cap.grab():
            t=cap.get(0)/1000
            if not math.isfinite(t):raise ValueError('Missing camera timestamps.')
            if t<start-.0001:continue
            if t>=start+length-.0001:return
            if t<=last:continue
            ok,f=cap.retrieve()
            if not ok:raise ValueError('Frame decode failed.')
            if last<0 and t-start>.25:raise ValueError('Could not seek accurately. Try a shorter local clip.')
            last=t
            h,w=f.shape[:2]
            k=min(1,720/max(h,w))
            yield t,cv2.resize(f,(max(2,round(w*k/2)*2),max(2,round(h*k/2)*2)),interpolation=cv2.INTER_AREA)
    finally:cap.release()

def iou(a,b):
    if a is None or b is None:return 0
    w=max(0,min(a[2],b[2])-max(a[0],b[0]))
    h=max(0,min(a[3],b[3])-max(a[1],b[1]))
    return w*h/max(1e-9,(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-w*h)

def appearance(f,b):
    h,w=f.shape[:2]
    l,t,r,d=b
    crop=f[int(h*(t+.18*(d-t))):int(h*(t+.78*(d-t))),int(w*(l+.24*(r-l))):int(w*(r-.24*(r-l)))]
    if not crop.size:return None
    hist=cv2.calcHist([cv2.cvtColor(crop,cv2.COLOR_BGR2HSV)],[0,1,2],None,[12,4,4],[0,180,0,256,0,256])
    return (hist/max(1,hist.sum()))**.5

def run(folder,cfg,work):
    started=time.monotonic()
    def progress(stage,n):
        if (folder/'cancel').exists():raise InterruptedError()
        write(folder/'status.json',dict(state='running',stage=stage,progress=round(n,1)))
    progress('Reading recording',1)
    ts=[]
    path=ROOT/'data'/'uploads'/(cfg['video']+'.mp4')
    def file(i):return str(work/(str(i)+'.jpg'))
    for t,f in read_frames(path,cfg['start'],cfg['length']):
        if len(ts)>=3600:raise ValueError('Use a shorter interval (max 3,600 frames).')
        if not cv2.imwrite(file(len(ts)),f,[1,94]):raise ValueError('Insufficient disk space.')
        ts.append(t)
        if len(ts)%30==0:progress('Reading recording',1+9*(t-cfg['start'])/cfg['length'])
    N=len(ts)
    if N<2:raise ValueError('Choose a readable interval with at least two frames.')
    def frame(i):return cv2.imread(file(i))
    refs={}
    for pt in cfg['marks']:
        i=min(range(N),key=lambda j:abs(ts[j]-pt['at']))
        if abs(ts[i]-pt['at'])>.22:raise ValueError('A selection falls outside the decoded clip.')
        refs[i]=pt['box']
    samples=[appearance(frame(i),b) for i,b in refs.items()]
    samples=[a for a in samples if a is not None]
    if not samples:raise ValueError('Select the full person.')
    progress('Loading YOLO11',10)
    model,device=detector()
    import torch
    yolo={}
    ids=[]
    for i,t in enumerate(ts):
        if not ids or int(t)!=int(ts[ids[-1]]):ids.append(i)
    for j in range(0,len(ids),4):
        group=ids[j:j+4]
        rows=infer(model,[cv2.resize(frame(i),(960,540)) for i in group],device,.15)
        yolo.update(zip(group,rows))
        progress('YOLO11 cross-check',11+8*j/len(ids))
    del model
    if torch.cuda.is_available():torch.cuda.empty_cache()
    progress('Loading SAM 2.1',20)
    p=engine(ROOT/'models'/'sam2.1_t.pt')
    class Frames:
        def __init__(self,seq):self.seq=seq
        def __len__(self):return len(self.seq)
        def __iter__(self):
            for i in self.seq:yield frame(i)
    anchors=sorted(refs)
    spans=[]
    for n,i in enumerate(anchors):
        if n==0 and i>0:spans.append(range(i,-1,-1))
        if n+1<len(anchors):
            j=anchors[n+1]
            spans.extend([range(i,j),range(j,i,-1)])
        elif i<N-1:spans.append(range(i,N))
    # Reuse only identical directed spans of the same unchanged local recording.
    fingerprint=[cfg['video'],path.stat().st_size,path.stat().st_mtime_ns,ts]
    old={}
    if cfg.get('prior'):
        prior=folder.parent/cfg['prior']/'spans.json'
        if prior.is_file():
            cached=json.loads(prior.read_text())
            if cached['source']==fingerprint:old=cached['spans']
    saved={}
    reused=0
    results=[[] for _ in ts]
    total=sum(map(len,spans))
    done=0
    for seq in spans:
        if len(seq)<=1:continue
        key=json.dumps([seq.start,seq.stop,seq.step,refs[seq.start]])
        boxes=old.get(key)
        if boxes is not None:reused+=len(seq)
        else:boxes=track(p,Frames(seq),refs[seq.start])
        saved[key]=[]
        for i,b in zip(seq,boxes,strict=True):
            saved[key].append(b)
            results[i].append(b)
            done+=1
            if done%5==0 or done==1:progress('Tracking backward' if seq.step<0 else 'Tracking forward',20+63*done/total)
    # CCTV timestamps often alternate 40 and 80 ms for a 15 fps export.
    steps=np.diff(ts)
    stable=steps[steps<=1.8*np.median(steps)]
    delta=float(stable.mean())
    if abs(1/delta-round(1/delta))<.08:delta=1/round(1/delta)
    if not .008<=delta<=1.1:raise ValueError('Invalid frame timing.')
    rate=1/delta
    h,w=frame(0).shape[:2]
    movie=folder/'review.mp4'
    out=cv2.VideoWriter(str(movie),cv2.CAP_MSMF,cv2.VideoWriter_fourcc(*'avc1'),rate,(w,h))
    if not out.isOpened():raise ValueError('H.264 encoder unavailable on this Windows installation.')
    confirmed=unknown=0.
    conflicts=0
    try:
        with (folder/'report.csv').open('w',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['recording_seconds','status','x1','y1','x2','y2','YOLO11_check'])
            for i,t in enumerate(ts):
                if i%20==0:progress('Rendering review',83+16*i/N)
                f=frame(i)
                choices=results[i]
                b=refs.get(i) or next((b for b in choices if b is not None),None)
                agreed=len(choices)<2 or iou(*choices)>=.36
                a=appearance(f,b) if b else None
                colour=max(float((a*r).sum()) for r in samples) if a is not None else 0
                status='Selected' if i in refs else 'Tracked' if agreed and colour>=.66 and b and (b[2]-b[0])*(b[3]-b[1])<.8 else 'Review'
                check='Not sampled'
                if i in yolo:
                    check='No match'
                    if any(iou(b,r)>.25 for r in yolo[i]):check='Overlap'
                    elif any(r[4]>.55 for r in yolo[i]):
                        check='Conflict';conflicts+=1
                        if i not in refs:status='Review'
                dt=min(1.5*delta,ts[i+1]-t if i+1<N else min(delta,cfg['start']+cfg['length']-t))
                if status=='Review':unknown+=dt
                else:confirmed+=dt
                writer.writerow([round(t,4),status,*(b or ['']*4),check])
                color=(0,180,255) if status=='Review' else (70,215,126)
                if b:cv2.rectangle(f,(int(b[0]*w),int(b[1]*h)),(int(b[2]*w),int(b[3]*h)),color,2)
                cv2.rectangle(f,(0,0),(min(290,w),29),(42,35,24),-1)
                cv2.putText(f,f'{t:.2f}s  {status}',(6,21),0,.55,color,1,cv2.LINE_AA)
                out.write(f)
    finally:out.release()
    v=cv2.VideoCapture(str(movie))
    ok=v.read()[0] and abs(v.get(7)-N)<=1
    v.release()
    if not ok:raise ValueError('Video validation failed.')
    progress('Finalizing',99)
    write(folder/'spans.json',dict(source=fingerprint,spans=saved))
    write(folder/'status.json',dict(state='complete',reused=reused,progress=100,frames=N,tracked=round(confirmed,2),review=round(unknown,2),gaps=round(max(0,ts[-1]+delta-ts[0]-confirmed-unknown),2),conflicts=conflicts,elapsed=round(time.monotonic()-started,1),start=ts[0],fps=rate))
if __name__=='__main__':
    folder=Path(sys.argv[1])
    try:
        with tempfile.TemporaryDirectory(dir=folder) as d:run(folder,json.loads((folder/'config.json').read_text()),Path(d))
    except Exception as e:
        if isinstance(e,InterruptedError):write(folder/'status.json',{'state':'cancelled'})
        else:
            traceback.print_exc()
            write(folder/'status.json',dict(state='failed',error=str(e)[:200]))
