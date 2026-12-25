import errno
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile, status
from starlette.concurrency import run_in_threadpool

router = APIRouter()
UPLOAD_DIR = Path(__file__).resolve().parent.parent / "data" / "uploads"
MAX_BYTES = 1024 * 1024 * 1024  # 1 GiB
CHUNK_BYTES = 1024 * 1024


@router.post("/videos/stream", status_code=status.HTTP_201_CREATED)
async def stream_video(request: Request, size: int = Query(gt=0)):
    if request.headers.get("content-type") != "video/mp4":
        raise HTTPException(415, "Choose an MP4 file.")
    length = request.headers.get("content-length")
    if length is not None and length != str(size):
        raise HTTPException(400, "Upload size differs from the selected file.")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if size + 256 * CHUNK_BYTES > shutil.disk_usage(UPLOAD_DIR).free:
        raise HTTPException(507, "Free more disk space on the ClassPulse computer and retry.")

    video_id = uuid4().hex
    temp_path = UPLOAD_DIR / f"{video_id}.part"
    written = 0
    try:
        with temp_path.open("xb") as target:
            async for chunk in request.stream():
                written += len(chunk)
                if written > size:
                    raise HTTPException(400, "Received more bytes than expected.")
                if chunk:
                    await run_in_threadpool(target.write, chunk)
        if written != size:
            raise HTTPException(400, "Upload was incomplete. Select the file and retry.")
        temp_path.replace(temp_path.with_suffix(".mp4"))
    except OSError as error:
        if error.errno == errno.ENOSPC:
            raise HTTPException(507, "The ClassPulse disk is full.") from error
        raise
    finally:
        temp_path.unlink(missing_ok=True)
    return {"video_id": video_id, "size_bytes": written}


@router.post("/videos", status_code=status.HTTP_201_CREATED)
def upload_video(file: UploadFile = File(...)):
    if Path(file.filename or "").suffix.lower() != ".mp4":
        raise HTTPException(status_code=415, detail="Choose an MP4 file.")

    video_id = uuid4().hex
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    temp_path = UPLOAD_DIR / f"{video_id}.part"
    final_path = UPLOAD_DIR / f"{video_id}.mp4"
    size_bytes = 0

    try:
        with temp_path.open("xb") as target:
            while chunk := file.file.read(CHUNK_BYTES):
                size_bytes += len(chunk)
                if size_bytes > MAX_BYTES:
                    raise HTTPException(status_code=413, detail="File exceeds 1 GiB.")
                target.write(chunk)

        if size_bytes == 0:
            raise HTTPException(status_code=400, detail="File is empty.")

        temp_path.replace(final_path)
    finally:
        temp_path.unlink(missing_ok=True)

    return {"video_id": video_id, "size_bytes": size_bytes}

import math
import threading
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

_conversion = threading.Lock()

def _normalize(raw, output, force=False, offset=0, seconds=0):
    import cv2
    # Only decode local binary video containers. Do not accept URLs or playlists.
    with raw.open('rb') as f:
        head=f.read(1024)
    iso=head[4:8] in (b'ftyp',b'moov',b'mdat',b'wide',b'free')
    # DVRs can prepend a private IMKH header to MPEG-PS, even with .mp4 filenames.
    dvr=head.startswith(b'IMKH') and head.find(bytes.fromhex('000001ba'),4)>=4
    if not (dvr or iso or head.startswith((b'RIFF',bytes.fromhex('1a45dfa3'),bytes.fromhex('3026b275'),b'FLV',b'OggS',bytes.fromhex('000001ba'),bytes.fromhex('000001b3'))) or
            (len(head)>400 and any(head[i]==head[i+188]==head[i+376]==71 for i in (0,4)))):
        raise HTTPException(415,'Unsupported container. Use a standard MP4, MOV, AVI, MKV, WebM, WMV or MPEG recording.')
    if not _conversion.acquire(blocking=False):
        raise HTTPException(429,'A conversion is in progress. Try again after it finishes.')
    cap=out=check=None
    try:
        cap=cv2.VideoCapture(str(raw),cv2.CAP_FFMPEG)
        ok,frame=cap.read()
        if not ok:raise HTTPException(422,'Cannot decode this recording. Export a non-encrypted video from the camera.')
        fps=cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or not 0.1<=fps<=240:raise HTTPException(422,'Invalid recording frame rate.')
        codec=int(cap.get(cv2.CAP_PROP_FOURCC)).to_bytes(4,'little').lower()
        # CP native DVR storage. Keep camera timestamps for analysis.
        if not force and (dvr or (iso and codec in (b'avc1',b'h264'))):
            cap.release()
            raw.replace(output)
            return False
        h,w=frame.shape[:2]
        if min(w,h)<16 or w*h>34000000:raise HTTPException(422,'Unsupported video resolution.')
        scale=min(1,1920/max(w,h))
        dims=tuple(max(2,int(x*scale)//2*2) for x in (w,h))
        expected=cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if dvr:
            # Estimate actual cadence from the media clock, not container FPS.
            start=cap.get(cv2.CAP_PROP_POS_MSEC)
            sample=0
            for _ in range(150):
                if not cap.grab():break
                sample+=1
                elapsed=cap.get(cv2.CAP_PROP_POS_MSEC)-start
            if sample>=3 and elapsed>0:
                measured=1000*sample/elapsed
                if 0.5<=measured<=120:
                    fps=round(measured) if abs(round(measured)-measured)<.04 else round(measured,3)
            cap.release()
            cap=cv2.VideoCapture(str(raw),cv2.CAP_FFMPEG)
            ok,frame=cap.read()
            if not ok:raise HTTPException(422,'Cannot reopen the CCTV recording.')
            expected=0 # PS frame count is derived from the incorrect header rate.
        if (offset or seconds) and not dvr:
            raise HTTPException(422,'Segment selection requires a CCTV recording.')
        if offset:
            if offset>=10:cap.set(cv2.CAP_PROP_POS_MSEC,(offset-8)*1000)
            start+=offset*1000
            while ok and cap.get(cv2.CAP_PROP_POS_MSEC)<start-500/fps:
                ok=cap.grab()
            if ok:ok,frame=cap.retrieve()
            if not ok or abs(cap.get(cv2.CAP_PROP_POS_MSEC)-start)>500:
                raise HTTPException(422,'Start time outside recording or not seekable.')
        for api,tag in [(cv2.CAP_MSMF,'avc1'),(cv2.CAP_FFMPEG,'vp09')]:
            out=cv2.VideoWriter(str(output),api,cv2.VideoWriter_fourcc(*tag),fps,dims)
            if out.isOpened():break
            out.release()
        if not out.isOpened():raise HTTPException(422,'No compatible local video encoder is available.')
        n=0
        while ok and (not seconds or n<round(fps*seconds)):
            if n%120==0 and output.exists() and output.stat().st_size>max(1024**3,raw.stat().st_size*3):
                raise HTTPException(413,'Conversion too large. Export a shorter H.264 MP4 clip.')
            if n%120==0 and shutil.disk_usage(output.parent).free<256*CHUNK_BYTES:
                raise HTTPException(507,'Insufficient space to convert this recording.')
            repeats=1
            if dvr:
                stamp=cap.get(cv2.CAP_PROP_POS_MSEC)-start
                if not math.isfinite(stamp):raise HTTPException(422,'Invalid CCTV time.')
                shift=round(stamp*fps/1000)-n
                if abs(shift)>max(3,fps*.5):
                    raise HTTPException(422,'CCTV timestamp discontinuity. Export the affected segment separately.')
                # Resample minor timestamp jitter only. Never fill a long camera outage.
                if shift>=2:repeats=2
                elif shift<=-2:repeats=0
            scaled=frame if frame.shape[1::-1]==dims else cv2.resize(frame,dims,interpolation=cv2.INTER_AREA)
            for _ in range(repeats):
                out.write(scaled)
                n+=1
            ok,frame=cap.read()
        out.release()
        if expected>0 and abs(n-expected)>max(3,expected*.03):
            raise HTTPException(422,'Frame count changed while decoding. Export a constant-frame-rate MP4 and retry.')
        check=cv2.VideoCapture(str(output),cv2.CAP_FFMPEG)
        if not check.read()[0] or abs(check.get(cv2.CAP_PROP_FRAME_COUNT)-n)>1 or abs(check.get(cv2.CAP_PROP_FPS)-fps)>max(.02,.002*fps):
            raise HTTPException(422,'Could not verify the converted video. Please export H.264 MP4.')
        return True
    except (cv2.error,OverflowError,ValueError) as e:
        raise HTTPException(422,'Unsupported, incomplete or damaged video.') from e
    finally:
        for obj in (out,cap,check):
            if obj is not None:obj.release()
        _conversion.release()

@router.post('/videos/compatible')
async def compatible(request: Request,size:int=Query(gt=0),preview:bool=False, offset:int=0, seconds:int=0):
    if not 0<=offset<=604800 or not 0<=seconds<=86400 or ((seconds or offset) and not preview):
        raise HTTPException(422,'Invalid preview interval.')
    if request.headers.get('content-type')!='application/octet-stream':
        raise HTTPException(415,'Select a local video.')
    UPLOAD_DIR.mkdir(parents=True,exist_ok=True)
    if size+256*CHUNK_BYTES>shutil.disk_usage(UPLOAD_DIR).free:
        raise HTTPException(507,'Not enough free space for this recording.')
    identifier=uuid4().hex
    raw=UPLOAD_DIR/(identifier+'.source')
    output=UPLOAD_DIR/(identifier+'.converting.mp4')
    written=0
    handed=False
    try:
        with raw.open('xb') as dest:
            async for block in request.stream():
                written+=len(block)
                if written>size:raise HTTPException(400,'File size mismatch.')
                if block:await run_in_threadpool(dest.write,block)
        if written!=size:raise HTTPException(400,'Upload incomplete.')
        converted=await run_in_threadpool(_normalize,raw,output,preview,offset,seconds)
        if preview:
            response=FileResponse(output,media_type='video/mp4',background=BackgroundTask(output.unlink,missing_ok=True))
            handed=True
            return response
        final=UPLOAD_DIR/(identifier+'.mp4')
        output.replace(final)
        return {'video_id':identifier,'size_bytes':final.stat().st_size,'converted':converted}
    except OSError as e:
        raise HTTPException(507 if e.errno==errno.ENOSPC else 422,'Could not store or convert the selected video.') from e
    finally:
        raw.unlink(missing_ok=True)
        if not handed:output.unlink(missing_ok=True)
