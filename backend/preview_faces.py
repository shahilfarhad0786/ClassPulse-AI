"""Local display-only redaction. Never feed masked pixels into analysis."""
import base64
import os
import threading
from pathlib import Path

_lock = threading.Lock()
_model = None

def heads(frame):
    global _model
    if _model is None:
        from .role_checks import Role
        root = Path(__file__).resolve().parents[1]
        os.environ.update(YOLO_OFFLINE='true', YOLO_AUTOINSTALL='false',
                          YOLO_CONFIG_DIR=str(root/'data/teacher_settings'),
                          DO_NOT_TRACK='1', WANDB_DISABLED='true')
        _model = Role(root,'cpu').pose
        if _model is None:
            raise RuntimeError('Local pose model unavailable')
    height,width=frame.shape[:2]
    spans=[(0,0,width,height)]
    tw,th=round(.56*width),round(.56*height)
    spans.extend((x,y,x+tw,y+th) for y in (0,height-th) for x in (0,width-tw))
    seen=[]
    for x,y,r,b in spans:
        result = _model.predict(frame[y:b,x:r], imgsz=960 if r==width and x==0 else 768,
                                device='cpu',verbose=False,conf=.16,save=False,max_det=120)[0]
        for l,t,u,v in regions(result):
            cx,cy=(l+u)/2+x,(t+v)/2+y
            if x and cx<x+6 or y and cy<y+6 or r<width and cx>r-6 or b<height and cy>b-6:continue
            if any(abs(cx-i)<.3*(u-l) and abs(cy-j)<.3*(v-t) for i,j in seen):continue
            seen.append((cx,cy))
            yield l+x,t+y,u+x,v+y

def regions(result):
    for box, points in zip(result.boxes.xyxy.tolist(),result.keypoints.data.tolist(),strict=True):
        x,y,r,b = box
        w,h = r-x,b-y
        visible = [(u,v) for u,v,c in points[:5] if c>=.3 and u>0 and v>0]
        if visible:
            xs,ys = zip(*visible)
            cx,cy = (max(xs)+min(xs))/2,(max(ys)+min(ys))/2
            radius = max(10, .12*h, min(.36*w,.22*h), .87*(max(xs)-min(xs)))
        else:
            # Side and rear views can have no visible nose or eyes.
            cx,cy = (x+r)/2,y+.15*h
            radius = max(10,.16*h,min(.42*w,.27*h))
        yield (cx-radius,cy-1.2*radius,cx+radius,cy+1.4*radius)

def redact(encoded):
    import cv2
    import numpy as np
    frame = cv2.imdecode(np.frombuffer(base64.b64decode(encoded),np.uint8),cv2.IMREAD_COLOR)
    if frame is None:raise ValueError('Invalid preview')
    with _lock:
        boxes = list(heads(frame))
    H,W = frame.shape[:2]
    count = 0
    for left,top,right,bottom in boxes:
        x,y,r,b=max(0,int(left)),max(0,int(top)),min(W,int(right)+1),min(H,int(bottom)+1)
        if r<=x or b<=y:continue
        roi=frame[y:b,x:r]
        tiny=cv2.resize(roi,(4,4),interpolation=cv2.INTER_AREA)
        roi[:]=cv2.GaussianBlur(cv2.resize(tiny,(r-x,b-y)),(0,0),max(2,(r-x)/8))
        count+=1
    if not count:
        frame=cv2.resize(cv2.resize(frame,(14,8),interpolation=cv2.INTER_AREA),(W,H))
    ok,data=cv2.imencode('.jpg',frame,[cv2.IMWRITE_JPEG_QUALITY,85])
    if not ok:raise RuntimeError('Preview encoding failed')
    return base64.b64encode(data).decode('ascii'),count

def protect(state):
    raw=state.pop('preview',None)
    if not raw:return
    state['face_count']=0
    try:
        state['preview'],state['face_count']=redact(raw)
    except Exception:
        # A blank frame keeps the controls usable without revealing the input.
        state['preview']=''
        state['face_error']=True
