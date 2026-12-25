"""Refine only weak or changing spans. All returned predictions use actual sampled frames."""

# One bounded window of analysis samples. Inference microbatches remain separate.
WINDOW = 25

def thumbnail(item):
    import cv2
    return cv2.cvtColor(cv2.resize(item[1],(160,96),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)

def transient(left,right,middle):
    # A local change relative to both endpoints triggers inference, never a positive label.
    import cv2,numpy as np
    if left is None or not middle:return False
    end=thumbnail(right)
    for item in middle:
        img=thumbnail(item)
        both=cv2.min(cv2.absdiff(left,img),cv2.absdiff(end,img))
        mask=(both>30).astype('uint8')
        if not 30<=cv2.countNonZero(mask)<=mask.size*.35:continue
        if cv2.boxFilter(mask,cv2.CV_16U,(8,12),normalize=False,borderType=cv2.BORDER_CONSTANT).max()>=30:
            return True
    return False

def adaptive(batches,predict,enabled,cut,quick=False):
    if not enabled:
        for rows in batches:yield rows,predict(rows)
        return
    prev=left=prior_time=None
    pending=[]
    def uncertain(pair):
        boxes,name=pair
        return bool(boxes) and ('V8' in name or min(b[4] for b in boxes)<max(.4,cut+.12))
    def changes(a,b):
        if len(a[0])!=len(b[0]) or uncertain(a) or uncertain(b):return True
        return any(min(max(abs(x-y) for x,y in zip(p[:4],q[:4])) for q in b[0])>.1 for p in a[0])
    def flush():
        nonlocal prev,pending,left,prior_time
        if not pending:return
        ids=list(range(4,len(pending),5))
        if prev is None:ids.insert(0,0)
        if ids[-1:]!=[len(pending)-1]:ids.append(len(pending)-1)
        # At low or variable FPS five frames can span more than the reporting
        # gap. Use intermediate real samples, never bridge a recording outage.
        bounded=[]
        last=-1
        for i in ids:
            while i>last+1 and pending[i][0]-(pending[last][0] if last>=0 else prior_time)>3:
                start=pending[last][0] if last>=0 else prior_time
                choices=[j for j in range(last+1,i) if pending[j][0]-start<=2.5]
                last=choices[-1] if choices else last+1
                bounded.append(last)
            bounded.append(i)
            last=i
        ids=bounded
        prior_time=pending[-1][0]
        coarse=[]
        for n in range(0,len(ids),6):
            coarse.extend(predict([pending[i] for i in ids[n:n+6]]))
        take=dict(zip(ids,coarse,strict=True))
        more=[]
        last=-1
        for i,res in zip(ids,coarse,strict=True):
            if prev is not None:
                recheck=changes(prev,res)
                if not recheck and not res[0]:
                    recheck=transient(left,pending[i],pending[last+1:i])
                if recheck:
                    if quick and i-last>=3 and (prev[0] or res[0]):
                        more.append((last+i)//2)
                    else:more.extend(range(last+1,i))
            left=None if res[0] else thumbnail(pending[i])
            prev=res
            last=i
        for n in range(0,len(more),6):
            extra=more[n:n+6]
            take.update(zip(extra,predict([pending[i] for i in extra]),strict=True))
        order=sorted(take)
        yield [pending[i] for i in order],[take[i] for i in order]
        pending=[]
    for batch in batches:
        for item in batch:
            pending.append(item)
            if len(pending)==WINDOW:yield from flush()
    yield from flush()
