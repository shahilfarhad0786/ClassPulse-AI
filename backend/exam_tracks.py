"""Short-lived exam hall tracks. Only observed boxes count toward presence."""
from math import hypot, exp

from functools import lru_cache


@lru_cache(maxsize=1)
def brightness_weights():
    import numpy as np
    # Split brightness across neighbouring bins without blending different hues.
    position = np.clip((np.arange(64) + .5) / 16 - .5, 0, 3)
    return np.maximum(0, 1-abs(position[:,None]-np.arange(4))).astype(np.float32)


def appearance_hist(hsv, hues):
    import cv2
    hist = cv2.calcHist([hsv],[0,1,2],None,[hues,4,64],[0,180,0,256,0,256])
    return hist @ brightness_weights()


def feature(frame, box):
    import cv2
    l,t,r,b=box
    w,h=r-l,b-t
    height,width=frame.shape[:2]
    crop=frame[max(0,int((t+.2*h)*height)):min(height,int((t+.58*h)*height)),
               max(0,int((l+.22*w)*width)):min(width,int((r-.22*w)*width))]
    if not crop.size:return None
    hist=appearance_hist(cv2.cvtColor(crop,cv2.COLOR_BGR2HSV),8)
    return (hist/hist.sum())**.5

def center(box):
    l,t,r,b=box
    return ((l+r)/2,(t+b)/2,b-t)

def assignment(pairs):
    """For up to two tracks, maximize total match quality, independent of input order."""
    groups={}
    for score,i,j in pairs:
        groups.setdefault(i,[]).append((score,i,j))
    if not groups:
        return ()
    # Only the two best choices per track matter when one can be taken by the other.
    rows=[sorted(row,reverse=True)[:2] for row in groups.values()]
    choices=[(r[0],) for r in rows]
    if len(rows)==2:
        choices.extend((a,b) for a in rows[0] for b in rows[1] if a[2]!=b[2])
    return max(choices,key=lambda c:sum(p[0] for p in c))

class ExamTracks:
    def __init__(self,continuity=False):
        self.role=None
        self.continuity=continuity
        self.live={}
        self.seq=0
        self.recovered=0
        self.velocity={}

    def update(self,now,items,threshold):
        # Strong detections seed a track. Weak ones may only continue a recent match.
        self.live={i:a for i,a in self.live.items() if now-a[0]<=min(60,5+2*a[3]) and now-a[4]<=60}
        self.velocity={i:v for i,v in self.velocity.items() if i in self.live}
        pairs=[]
        for i,(last,box,hist,hits,strong) in self.live.items():
            x,y,h=center(box)
            gap=now-last
            for j,(score,new,look) in enumerate(items):
                u,v,k=center(new)
                d=hypot(x-u,y-v)
                if min(k,h)<=0 or max(k,h)>2*min(k,h):continue
                similarity=float((hist*look).sum()) if hist is not None and look is not None else 0
                if d>min(.42,.06+.14*gap) or similarity<(.77 if gap>5 else .45):continue
                if score<threshold and (now-strong>5 or similarity<.8 or d>.13):continue
                if self.continuity and score<threshold:
                    if hits<2 or gap>2.1 or similarity<.90 or d>.085 or min(h,k)/max(h,k)<.76:continue
                # Use short-term motion only. Long gaps require a fresh visual match.
                if 0<gap<=3 and i in self.velocity:
                    vx,vy=self.velocity[i]
                    predicted=hypot(x+vx*gap-u,y+vy*gap-v)
                    d=.25*d+.75*predicted
                size=min(h,k)/max(h,k)
                quality=.47*similarity+.36*exp(-6*d)+.10*size+.07*score
                if self.role:
                    vis=self.role.match(i,new)
                    if vis is not None:
                        if vis<(.76 if gap>5 else .51):continue
                        quality=.66*quality+.34*vis
                pairs.append((quality,i,j))
        if self.continuity:
            # Reject uncertain weak associations in a crowd.
            pairs=[(q,i,j) for q,i,j in pairs if items[j][0]>=threshold or not any(
                (m==i or j==n) and (m,n)!=(i,j) and other>=q-.08 for other,m,n in pairs)]
        seen={}
        used=set()
        for _,i,j in assignment(pairs):
            if i in seen or j in used:continue
            last,old,hist,hits,strong=self.live[i]
            score,box,look=items[j]
            dt=now-last
            if 0<dt<=3 and score>=threshold:
                x,y,_=center(old)
                u,v,_=center(box)
                vx,vy=(u-x)/dt,(v-y)/dt
                speed=hypot(vx,vy)
                scale=min(1.,.15/max(speed,1e-8))
                self.velocity[i]=(vx*scale,vy*scale)
            else:
                self.velocity.pop(i,None)
            if score>=threshold and look is not None:
                if hist is None or dt>5:
                    hist=look
                else:
                    blend=.6*hist+.4*look
                    hist=blend/max(float((blend*blend).sum())**.5,1e-8)
            self.live[i]=(now,box,hist,hits+1,now if score>=threshold else strong)
            if self.role and now-last>5 and (self.role.match(i,box) or 0)>=.76:self.role.rematched+=1
            if now-last>5 or score<threshold:self.recovered+=1
            seen[i]=items[j]
            used.add(j)
        for j in sorted(range(len(items)),key=lambda j:-items[j][0]):
            score,box,look=items[j]
            if j in used or score<threshold or len(seen)>=2:continue
            if len(self.live)>=2:
                stale=min(set(self.live)-set(seen),key=lambda i:self.live[i][0])
                if now-self.live[stale][0]<5 and seen:continue
                # A lost pair must not hide a newly visible, unmatched candidate.
                # Allocate a fresh ID instead of assigning an old identity.
                del self.live[stale]
            self.seq+=1
            self.live[self.seq]=(now,box,look,1,now)
            seen[self.seq]=items[j]
        return sorted(seen.items(),key=lambda a:-a[1][0])

def corroborate(hits,previous,stamp):
    # Compare with the immediately preceding observation, not a stale identity.
    current={i:(stamp,row[2]) for i,row in hits}
    def accept(i,row):
        if row[0]>=.40:return True
        if i not in previous:return False
        t,look=previous[i]
        return (0<stamp-t<=2.65 and look is not None and row[2] is not None
                and float((look*row[2]).sum())>=.70)
    return [(i,row) for i,row in hits if accept(i,row)],current
