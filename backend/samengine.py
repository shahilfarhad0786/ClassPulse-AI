from pathlib import Path
import cv2,numpy as np,hashlib,os,sys
from types import SimpleNamespace
PIN='7402e0d864fa82708a20fbd15bc84245c2f26dff0eb43a4b5b93452deb34be69'
def engine(path):
    import torch
    from ultralytics.models.sam.predict import SAM2VideoPredictor
    if hashlib.sha256(path.read_bytes()).hexdigest()!=PIN:raise ValueError('SAM 2.1 weights failed verification.')
    p=SAM2VideoPredictor(overrides=dict(model=str(path),task='segment',mode='predict',imgsz=512,device=0 if torch.cuda.is_available() else 'cpu',save=False,verbose=False))
    p.setup_model()
    p.imgsz=[512,512]
    p._bb_feat_sizes=[(128,128),(64,64),(32,32)]
    p.model.set_imgsz(p.imgsz)
    return p
def track(p,frames,box):
    import torch
    p.dataset=SimpleNamespace(frames=len(frames),frame=0,mode='video')
    p.init_state(p)
    with torch.inference_mode():
        for i,frame in enumerate(frames):
            p.dataset.frame=i
            p.batch=(['frame'],[frame],[''])
            p.im=None
            im=p.preprocess([frame])
            h,w=frame.shape[:2]
            bb=np.array([box],dtype=np.float32)*[w,h,w,h] if not i else None
            logits,_=p.inference(im,bboxes=bb)
            mask=(logits[0]>0).cpu().numpy().astype('uint8')
            H,W=mask.shape
            scale=max(w/W,h/H)
            m=mask[:round(h/scale),:round(w/scale)]
            count,labels,stats,_=cv2.connectedComponentsWithStats(m)
            if count<=1: yield None;continue
            x,y,a,b,area=map(int,stats[1+stats[1:,4].argmax()])
            yield [x/m.shape[1],y/m.shape[0],(x+a)/m.shape[1],(y+b)/m.shape[0]] if area>=10 else None


