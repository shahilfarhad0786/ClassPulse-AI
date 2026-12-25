"""Run local monitoring models in an isolated process. No frames persisted."""
import sys, json, os, hashlib, time, contextlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PERSON_HASH = 'a79551df90c79834bcd3bb3845ef9d966b5449a3a9b2833ae8404778ca5d65d2'


def guard(event,args):
    if event.startswith('socket.') and event not in ('socket.__new__','socket.gethostname'):
        raise PermissionError('No network access in preview worker')


def person_detector(selected=None):
    import torch
    from torchvision.models.detection import ssdlite320_mobilenet_v3_large
    path = ROOT/'models/ssdlite320_mobilenet_v3_large_coco-a79551df.pth'
    if hashlib.sha256(path.read_bytes()).hexdigest() != PERSON_HASH:
        raise ValueError('Person checkpoint mismatch')
    device = ('cuda' if torch.cuda.is_available() else 'cpu') if selected is None else ('cuda' if selected==0 else 'cpu')
    if selected is None:torch.set_num_threads(3)
    net = ssdlite320_mobilenet_v3_large(weights=None, weights_backbone=None)
    net.load_state_dict(torch.load(path, map_location='cpu', weights_only=True))
    net.eval().to(device)

    @torch.inference_mode()
    def detect(frame):
        rgb = torch.from_numpy(frame[:, :, ::-1].copy()).to(device)
        output = net([rgb.permute(2,0,1).float()/255])[0]
        keep = (output['labels']==1) & (output['scores']>=.05)
        xy = output['boxes'][keep][:40]
        xy = xy / xy.new_tensor([960,540,960,540])
        return torch.cat((xy,output['scores'][keep][:40,None]),dim=1).cpu().tolist()
    return detect,device


def run():
    sys.path.insert(0,str(ROOT))
    sys.addaudithook(guard)
    import numpy as np, cv2
    from backend.classroom_worker import detector
    from backend.dual_detector import distinct
    people = teachers = None
    while header:=sys.stdin.buffer.read(4):
        size=int.from_bytes(header,'big')
        if not 0 < size <= 1500000:
            raise ValueError('Unexpected frame length')
        mode=sys.stdin.buffer.read(1)
        cut=int.from_bytes(sys.stdin.buffer.read(1),'big')/100
        data=sys.stdin.buffer.read(size)
        frame=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
        if frame is None or frame.shape[:2]!=(540,960): raise ValueError('Expected 960x540')
        if mode==b'P':
            if people is None:
                people=person_detector()
            detect,device=people
            start=time.perf_counter()
            boxes=[b for b in detect(frame) if b[4]>=cut]
            used='SSDLite'
        elif mode in (b'T',b'E'):
            if teachers is None:
                teachers=detector(sensitive=True)
            model,device,backup=teachers
            start=time.perf_counter()
            def infer(net,limit):
                result=net.predict(frame,device=device,imgsz=960,conf=limit,max_det=40,verbose=False,save=False)[0]
                return [[*xy,c] for xy,c in zip(result.boxes.xyxyn.tolist(),result.boxes.conf.tolist())]
            boxes=infer(model,.05)
            used='V4'
            if mode==b'E':
                if not any(b[4]>=cut for b in boxes):
                    extra=infer(backup,max(.175,cut))
                    if extra:
                        boxes=extra
                        used='V8'
                boxes=distinct(boxes)
        else:
            raise ValueError('Invalid detector')
        # Empty/covered feeds must not produce a track even at very low thresholds.
        if cv2.meanStdDev(cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY))[1].item() < 2:
            boxes=[]
        result=dict(boxes=boxes,model=used,ms=round((time.perf_counter()-start)*1000),
                    device='CUDA' if device in (0,'cuda') else 'CPU')
        print(json.dumps(result),file=sys.__stdout__,flush=True)

if __name__=='__main__':
    with contextlib.redirect_stdout(sys.stderr):run()

