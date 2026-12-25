from pathlib import Path
import json,sys,subprocess,threading,shutil,math,hashlib
from uuid import UUID,uuid4
from fastapi import APIRouter,HTTPException,Depends,Request,Query,Response
from fastapi.responses import FileResponse
from pydantic import BaseModel,Field
from .uploads import UPLOAD_DIR
from .classroom_worker import write
from .samengine import PIN
BASE=UPLOAD_DIR.parent/'precision'
MODEL=Path(__file__).resolve().parents[1]/'models'/'sam2.1_t.pt'
def admin(request:Request,response:Response):
    response.headers['Cache-Control']='private, no-store'
    if getattr(request.state,'role',None)!='admin':raise HTTPException(403,'Admin only.')
    if request.method=='POST' and request.headers.get('x-classpulse')!='precision':raise HTTPException(403,'Use the dashboard.')
router=APIRouter(prefix='/precision',dependencies=[Depends(admin)])
class Mark(BaseModel):
    at:float=Field(ge=0,allow_inf_nan=False)
    box:tuple[float,float,float,float]
class Config(BaseModel):
    prior:UUID|None=None
    start:float=Field(ge=0,le=604800)
    length:float=Field(ge=1,le=60)
    marks:list[Mark]=Field(min_length=1,max_length=8)
def source(video):
    p=UPLOAD_DIR/(video.hex+'.mp4')
    if not p.is_file():raise HTTPException(404,'Recording missing.')
    return p
@router.get('/{video}/frame')
def frame(video:UUID,at:float=Query(ge=0,le=604800)):
    from .precision_worker import read_frames
    import cv2
    reader=read_frames(source(video),at,1)
    try:
        t,f=next(reader)
        return Response(cv2.imencode('.jpg',f,[1,94])[1].tobytes(),media_type='image/jpeg',headers={'X-Time':str(t),'Cache-Control':'private, no-store'})
    except (ValueError,StopIteration):raise HTTPException(422,'No frame here. Check the recording time.')
    finally:reader.close()
def execute(folder,lock):
    try:
        with open(folder/'worker.log','wb') as log:
            subprocess.run([sys.executable,'-I','-B',str(Path(__file__).with_name('precision_worker.py')),str(folder)],stdout=log,stderr=log,check=True)
    except Exception:write(folder/'status.json',dict(state='failed',error='Worker stopped. Check the local worker log.'))
    finally:lock.release()
@router.post('/{video}/run')
def start(video:UUID,cfg:Config):
    from .main import analysis_lock
    source(video)
    for m in cfg.marks:
        l,t,r,b=m.box
        if not (0<=l<r<=1 and 0<=t<b<=1 and r-l>=.012 and b-t>=.04 and cfg.start<=m.at<cfg.start+cfg.length):raise HTTPException(422,'Check the selected boxes and time range.')
    if not MODEL.is_file() or hashlib.sha256(MODEL.read_bytes()).hexdigest()!=PIN:raise HTTPException(409,'Install the verified SAM 2.1 Tiny weights with the Precision updater.')
    if shutil.disk_usage(UPLOAD_DIR).free<1024**3:raise HTTPException(507,'Free at least 1 GB first.')
    if not analysis_lock.acquire(False):raise HTTPException(409,'Another scan is running.')
    try:
        folder=BASE/uuid4().hex
        folder.mkdir(parents=True)
        write(folder/'config.json',dict(video=video.hex,prior=cfg.prior.hex if cfg.prior else None,**cfg.model_dump(exclude={'prior'})))
        write(folder/'status.json',dict(state='running',stage='Starting',progress=0))
        threading.Thread(target=execute,args=(folder,analysis_lock),daemon=True).start()
        return {'id':folder.name}
    except Exception:analysis_lock.release();raise
def status(job):
    p=BASE/job.hex/'status.json'
    if not p.exists():raise HTTPException(404,'Review unavailable.')
    return json.loads(p.read_text())
@router.get('/jobs/{job}')
def poll(job:UUID):return status(job)
@router.post('/jobs/{job}/cancel')
def cancel(job:UUID):
    if status(job)['state']=='running':(BASE/job.hex/'cancel').touch()
    return {'ok':True}
@router.get('/jobs/{job}/{kind}')
def output(job:UUID,kind:str):
    if status(job)['state']!='complete' or kind not in ['review.mp4','report.csv']:raise HTTPException(404)
    return FileResponse(BASE/job.hex/kind,headers={'Cache-Control':'private, no-store'},media_type='video/mp4' if kind.endswith('mp4') else 'text/csv')
