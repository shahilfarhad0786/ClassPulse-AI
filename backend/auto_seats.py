"""Per-scan seat evidence. No fixed camera coordinates or stored identity."""
from collections import deque
from math import hypot
from backend.exam_tracks import center, feature

def similar(a,b):
    return a is not None and b is not None and float((a*b).sum()) >= .72

def compact(box):
    l,t,r,b=box
    return b-t>=.055 and r-l>.018 and .65 <= (b-t)*540/((r-l)*960) <= 2.32

def aligned(a,b):
    x,y,h=center(a)
    u,v,k=center(b)
    return .72*k<h<1.28*k and abs(x-u)<.31*(b[2]-b[0]) and abs(y-v)<.20*k

class AutoSeats:
    def __init__(self,detect):
        self.detect=detect
        self.samples=deque(maxlen=5)
        self.zones=[]
        self.history={}
        self.filtered=0
        self.next_sample=0

    def sample(self,t,frame):
        if t<self.next_sample:return
        self.next_sample=t+(2 if len(self.samples)<4 else 8)
        rows=[(r[:4],feature(frame,r[:4])) for r in self.detect(frame)
              if r[4]>=.43 and compact(r[:4])]
        self.samples.append(rows)
        stable=[]
        for box,look in rows:
            count=sum(any(aligned(box,b) and similar(look,f) for b,f in sample)
                      for sample in self.samples)
            if count>=3:stable.append((box,look))
        self.zones=[]
        for box,look in stable:
            x,y,h=center(box)
            for other,_ in stable:
                u,v,k=center(other)
                if .58*h<k<1.6*h and abs(y-v)<.52*h and .32*h<abs(x-u)<1.9*h:
                    self.zones.append((box,look))
                    break

    def protected(self,t,box,look):
        for start,last,b,f,moved in self.history.values():
            if moved and t-last<=4 and aligned(box,b) and similar(f,look):return True
        return False

    def blocked(self,t,box,look):
        if not compact(box) or self.protected(t,box,look):return False
        if any(aligned(box,b) and similar(look,f) for b,f in self.zones):
            self.filtered+=1
            return True
        return False

    def observe(self,t,hits):
        self.history={i:v for i,v in self.history.items() if t-v[1]<=4}
        for i,(_,box,look) in hits:
            x,y,h=center(box)
            start,_,_,prev,moved=self.history.get(i,((x,y),t,box,look,False))
            if not similar(prev,look):start,moved=(x,y),False
            moved=moved or hypot((x-start[0])*1.78,y-start[1])>.68*h
            self.history[i]=(start,t,box,look,moved)
