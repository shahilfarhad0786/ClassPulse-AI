"""Single teacher, two-stage association for recorded classrooms only."""
from math import hypot, exp
from backend.exam_tracks import feature, center
from backend.dual_detector import classroom_candidate

def similarity(a,b):
    return float((a*b).sum())

def zoom_people(frame,people,x,y,h):
    """Map local detector coordinates back to the source frame."""
    import cv2
    H,W=frame.shape[:2]
    w=min(W,max(1,round(W*max(.2,1.65*h))))
    d=min(H,max(1,round(H*max(.28,2.35*h))))
    l=max(0,min(W-w,round(x*W-w/2)))
    t=max(0,min(H-d,round(y*H-d/2)))
    image=cv2.resize(frame[t:t+d,l:l+w],(960,540))
    for a,b,c,e,score in people(image):
        if min(a,b)<.01 or max(c,e)>.99:continue
        yield [(l+a*w)/W,(t+b*d)/H,(l+c*w)/W,(t+e*d)/H,score]

class TeacherTrack:
    def __init__(self, people,seats=()):
        self.seats=seats
        self.zone=(0,0,1,1)
        self.min_height=0
        self.guard=self.role=None
        self.people=people
        self.seq=self.recovered=self.assists=0
        self.last=self.pending=None
        self.state='Searching'

    def update(self,now,frame,boxes,cut):
        def describe(rows,minimum):
            for l,t,r,b,s in rows:
                if s<minimum or r<=l or b<=t: continue
                left,top,right,bottom=self.zone
                if not (left <= (l+r)/2 <= right and top <= b <= bottom and b-t >= self.min_height):
                    continue
                box=[l,t,r,b]
                if self.seats:
                    from backend.dual_detector import in_seat
                    if in_seat(box,self.seats):continue
                look=feature(frame,box)
                if self.role:
                    if self.role.filter(self.guard,box,look):continue
                elif self.guard and self.guard.blocked(now,box,look):continue
                if look is not None: yield s,box,look
        proposals=sorted(describe(boxes,cut*.3),key=lambda p:-p[0])
        if self.last is not None and (now-self.last>(3 if cut==.10 else 10) or now-self.strong>10):
            self.last=None
        if self.last is None:
            ready=[p for p in proposals if classroom_candidate([*p[1],p[0]],cut)]
            # A weak silhouette must never tie or displace a standard candidate.
            if ready and ready[0][0]>=cut:ready=[p for p in ready if p[0]>=cut]
            if self.role and self.seq and now-self.strong<=(10 if cut==.10 else 30) and self.seq in self.role.views:
                ready=[p for p in ready if (self.role.match(self.seq,p[1]) or 0)>=.87
                       and similarity(self.anchor,p[2])>=.82]
            prev=self.pending
            self.pending=None
            if not ready or (len(ready)>1 and ready[0][0]-ready[1][0]<.06):
                self.state='Ambiguous' if ready else 'Searching'
                return [],'V4'
            candidate=ready[0]
            score,box,look=candidate
            x,y,h=center(box)
            if prev and 0<now-prev[0]<=2.65:
                u,v,k=center(prev[1])
                if (hypot(x-u,y-v)<=.17 and min(h,k)/max(h,k)>=.60
                        and similarity(look,prev[2])>=.69):
                    returning=False
                    if self.role and self.seq and now-self.strong<=(10 if cut==.10 else 30):
                        sim=self.role.match(self.seq,box)
                        returning=sim is not None and sim>=.87 and similarity(self.anchor,look)>=.82
                        if returning:self.role.rematched+=1
                    if not returning:self.seq+=1
                    self.anchor=self.look=look
                    self.views=[prev[2],look]
                    self.xy=(x,y,h)
                    self.velocity=(0.,0.)
                    self.last=self.strong=now
                    self.state='Tracking'
                    return [(self.seq,candidate)],'V4'
            self.pending=(now,box,look)
            self.state='Checking'
            return [],'V4'

        dt=now-self.last
        age=now-self.strong
        x,y,h=self.xy
        vx,vy=self.velocity
        limit=min(.35,.06+.12*dt)
        def rank(items,person=False):
            matches=[]
            for score,box,look in items:
                u,v,k=center(box)
                size=min(k,h)/max(k,h)
                strong=not person and score>=cut
                if not strong and age>5: continue
                colour=similarity(self.look,look)
                anchor=max(similarity(ref,look) for ref in self.views)
                dist=hypot(x-u,y-v)
                predicted=hypot(x+vx*min(dt,1.5)-u,y+vy*min(dt,1.5)-v)
                # Permit a rapid scale change only on an appearance and motion match.
                close=dt<=2.6 and min(dist,predicted)<.085 and colour>=.9 and anchor>=.88
                if size<((.40 if strong else .48) if close else (.58 if strong else .73)) or dist>limit: continue
                if colour<(.7 if strong and dt<=2 else .84) or anchor<(.57 if strong else .72): continue
                if not strong and min(dist,predicted)>.115:continue
                quality=.40*colour+.18*anchor+.27*exp(-8*predicted)+.10*size+.05*score
                if self.role:
                    vis=self.role.match(self.seq,box)
                    if vis is not None:
                        if vis<(.77 if dt>3 else .70):continue
                        quality=.68*quality+.32*vis
                matches.append((quality,(score,box,look)))
            return sorted(matches,key=lambda a:-a[0])
        # A stronger nearby distractor must also compete against the continuing track.
        matches=rank(proposals)
        source='V4'
        if self.people and not matches and age<=5 and h<.40 and 0<dt<=2:
            crop=zoom_people(frame,self.people,x+vx*dt,y+vy*dt,h)
            matches=rank(describe(crop,.60),True)
            source='SSDLite zoom'
        if self.people and not matches and age<=5:
            matches=rank(describe(self.people(frame),.55),True)
            source='SSDLite'
        if not matches or (len(matches)>1 and matches[0][0]-matches[1][0]<.06):
            self.state='Ambiguous' if matches or proposals else 'Searching'
            return [],'V4' if source=='V4' else 'V4+SSDLite'
        _,item=matches[0]
        score,box,look=item
        u,v,k=center(box)
        self.velocity=((u-x)/dt,(v-y)/dt) if .5<=dt<=2 else (0.,0.)
        if dt>1.8:self.recovered+=1
        self.xy=(u,v,k)
        self.last=now
        if source=='V4' and score>=cut:
            self.strong=now
            if score>=max(cut,.45) and dt<=2.6 and similarity(self.anchor,look)>=.75 and similarity(self.look,look)>=.81:
                self.views=self.views[:2]+self.views[2:][-3:]+[look]
            blend=.75*self.look+.25*look
            self.look=blend/max(1e-8,similarity(blend,blend)**.5)
            self.state='Tracking'
        else:
            self.assists+=1
            self.state='Person match' if source.startswith('SSDLite') else 'Weak match'
        return [(self.seq,item)],source

