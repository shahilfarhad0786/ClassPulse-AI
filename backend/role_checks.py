"""Short-term visual association only. No face templates or persistent person data."""
from collections import deque
from math import hypot
from .exam_tracks import center, appearance_hist

def posture(points):
    # COCO shoulders, hips, knees and ankles. Require a visible bent thigh.
    votes=[]
    for i in (5,6):
        s,h,k,a=(points[j] for j in (i,i+6,i+8,i+10))
        if min(s[2],h[2],k[2])<.55:continue
        torso=h[1]-s[1]
        if torso<9:continue
        dx,dy=abs(k[0]-h[0]),k[1]-h[1]
        if dx>.42*torso and abs(dy)<.54*torso and dx>abs(dy)*1.2:
            if a[2]<.55 or a[1]-k[1]>.28*torso:votes.append('bent')
        elif dy>.54*torso and dy>dx*1.35 and a[2]>=.55 and a[1]-k[1]>.42*torso:
            votes.append('upright')
    return votes[0] if votes and len(set(votes))==1 else 'unknown'

def overlap(a,b):
    l,t,r,d=a
    x,y,u,v=b
    m=max(0,min(r,u)-max(l,x))*max(0,min(d,v)-max(t,y))
    return m/max(1e-8,(r-l)*(d-t)+(u-x)*(v-y)-m)

def signature(frame,b):
    import cv2,numpy as np
    h,w=frame.shape[:2]
    l,t,r,d=[max(0,int(a*v)) for a,v in zip(b,(w,h,w,h))]
    crop=frame[t:d,l:r]
    if crop.shape[0]<28 or crop.shape[1]<10:return None
    crop=cv2.resize(crop,(32,80))[:,6:26]
    hsv=cv2.cvtColor(crop,cv2.COLOR_BGR2HSV)
    gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY).astype('float32')
    gx=cv2.Sobel(gray,-1,1,0)
    gy=cv2.Sobel(gray,-1,0,1)
    mag,angle=cv2.cartToPolar(gx,gy)
    out=[]
    for band in (slice(14,32),slice(32,48),slice(48,69)):
        c=appearance_hist(hsv[band],10).ravel()
        edge=np.bincount(((angle[band]*8/np.pi).astype(int)%8).ravel(),weights=mag[band].ravel(),minlength=8)
        out.extend([np.sqrt(c/c.sum()),.42*np.sqrt(edge/max(1,edge.sum()))])
    v=np.concatenate(out)
    return v/max(np.linalg.norm(v),1e-8)

class Role:
    def __init__(self,root,device):
        self.device=device
        self.pose=None
        self.fresh()
        self._load(root)

    def fresh(self):
        """Drop per-period visual state while retaining loaded pose weights."""
        self.people=[]
        self.views={}
        self.moves=[]
        self.crowd_until=-1
        self.stationary=[]
        self.frame=None
        self.cache={}
        self.next_pose=-1
        self.prepared={}
        self.use_batches=self.device==0
        self.checked=self.rejected=self.rematched=0

    def _load(self,root):
        self.status='Not installed'
        path=root/'models/role_pose.pt'
        if path.is_file():
            try:
                import hashlib
                from .pose_pin import SHA
                if hashlib.sha256(path.read_bytes()).hexdigest()!=SHA:raise ValueError()
                from ultralytics import YOLO
                self.pose=YOLO(str(path))
                if self.pose.task!='pose':raise ValueError()
                self.status='Ready'
            except Exception:
                self.pose=None
                self.status='Load failed'

    def prepare(self,batch,results):
        """Group only the GPU pose checks already due in this scan window."""
        self.prepared.clear()
        if not self.use_batches or self.pose is None:return
        due=self.next_pose
        picked=[]
        for (t,frame),(boxes,_) in zip(batch,results,strict=True):
            if boxes and t>=due:
                picked.append((t,frame))
                due=t+1.9
        if len(picked)<2:return
        try:
            for i in range(0,len(picked),4):
                chunk=picked[i:i+4]
                output=self.pose.predict([frame for _,frame in chunk],imgsz=640,
                    device=self.device,verbose=False,conf=.32,save=False)
                for (stamp,_),result in zip(chunk,output,strict=True):
                    self.prepared[stamp]=self.parse_pose(result)
        except Exception:
            # Retry on individual frames when batch inference is unavailable.
            self.use_batches=False
            self.prepared.clear()

    @staticmethod
    def parse_pose(result):
        return [(b,posture(k)) for b,k in zip(result.boxes.xyxyn.tolist(),
                                                result.keypoints.data.tolist(),strict=True)]

    def begin(self,t,frame,candidates):
        self.frame,self.t,self.cache=frame,t,{}
        self.views={i:v for i,v in self.views.items() if t-v[-1][0]<=60}
        self.moves=[p for p in self.moves if t-p[0]<=9]
        if not candidates or self.pose is None or t<self.next_pose:return
        self.next_pose=t+1.9
        self.people=[]
        try:
            if t in self.prepared:
                self.people=self.prepared.pop(t)
            else:
                result=self.pose.predict(frame,imgsz=640,device=self.device,verbose=False,conf=.32,save=False)[0]
                self.people=self.parse_pose(result)
            if len(self.people)>=4:self.crowd_until=t+5
            self.checked+=1
            self.status='Active'
        except Exception:
            self.pose=None
            self.people=[]
            self.status='Inference failed'

    def sig(self,b):
        key=tuple(b)
        if key not in self.cache:self.cache[key]=signature(self.frame,b)
        return self.cache[key]

    def match(self,i,b):
        refs=self.views.get(i)
        if not refs:return None
        sig=self.sig(b)
        if sig is None:return None
        return max(float(sig@r[1]) for r in refs)

    def remember(self,hits,cut):
        for i,(score,b,_) in hits:
            if score<cut:continue
            sig=self.sig(b)
            if sig is None:continue
            refs=self.views.setdefault(i,deque(maxlen=5))
            if refs and self.t-refs[-1][0]<1:continue
            if refs and self.match(i,b)<.70:continue
            refs.append((self.t,sig))

    def filter(self,guard,b,look):
        if not guard:return False
        from .auto_seats import aligned,similar
        x,y,h=center(b)
        near=any(aligned(b,v) and similar(f,look) for v,f in guard.zones)
        pose='unknown'
        if self.next_pose-self.t>1.3:
            ranked=sorted(((overlap(b,v),p) for v,p in self.people),reverse=True)
            if ranked and ranked[0][0]>=.48 and (len(ranked)==1 or ranked[0][0]-ranked[1][0]>.12):
                pose=ranked[0][1]
        if pose=='upright':return False
        if guard.protected(self.t,b,look):return False
        # In a crowd, neighbouring seats may be occluded. Check the individual
        # candidate across frames even when no row cluster can be established.
        aspect=h*540/max(1,(b[2]-b[0])*960)
        clipped=b[3]>=.985 and (b[0]<.025 or b[2]>.975)
        if self.t<=self.crowd_until and .105<h<.55 and (aspect<1.58 or (clipped and aspect<2.35)):
            self.stationary=[v for v in self.stationary if self.t-v[0]<=10]
            same=[v for v in self.stationary if aligned(b,v[1]) and similar(look,v[2])]
            if not any(v[0]==self.t for v in same):
                self.stationary.append((self.t,b,look))
            # Two fast samples can otherwise lock a stationary seat before
            # the old 450 ms guard fires. Never use a duplicate from this frame.
            if any(t < self.t for t,_,_ in same) or pose=='bent':
                self.rejected+=1
                guard.filtered+=1
                return True
        if pose=='bent' or near:
            # Measure displacement of the lower body, discounting hand and head motion.
            prior=[p for p in self.moves if .25<=self.t-p[0]<=9 and
                   abs(x-p[1])<.17*h and abs(b[3]-p[2])<.14*h and similar(look,p[3])]
            if not any(p[0]==self.t and abs(x-p[1])<.12*h and abs(b[3]-p[2])<.12*h for p in self.moves):
                self.moves.append((self.t,x,b[3],look,pose))
            if (pose=='bent' and (near or any(p[4]=='bent' and self.t-p[0]>=1.9 for p in prior))) or (
                near and len(prior)>=2 and self.t-prior[0][0]>=3 and h/(b[2]-b[0])*540/960<2.55):
                self.rejected+=1
                guard.filtered+=1
                return True
        return guard.blocked(self.t,b,look)

