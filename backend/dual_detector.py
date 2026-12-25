"""V4 first, then V8 on unresolved exam samples only. All scores are raw."""
PRIMARY=.10
SECONDARY=.175
PIN8='1a9001d43a54d18e9a274c327445a262d1ed8ff14998b37134bf3ccddc3ac60b'

def infer(model,frames,device,cut,size=960):
    import torch
    results=model.predict(frames,imgsz=size,device=device,conf=cut,iou=.7,rect=True,
                          verbose=False,max_det=40,save=False,save_txt=False)
    if len(results)!=len(frames):raise RuntimeError('Detector returned incomplete batch')
    counts=[len(p.boxes) for p in results]
    rows=torch.cat([p.boxes.data for p in results],dim=0).detach().cpu().tolist() if sum(counts) else []
    offset=0
    out=[]
    for n in counts:
        out.append([[x[0]/960,x[1]/540,x[2]/960,x[3]/540,x[-2]] for x in rows[offset:offset+n] if x[-2]>=cut])
        offset+=n
    return out

def overlaps(a,b):
    x,y,r,t=a[:4]
    l,u,v,w=b[:4]
    shared=max(0,min(r,v)-max(x,l))*max(0,min(t,w)-max(y,u))
    return shared>.38*min((r-x)*(t-y),(v-l)*(w-u))

def distinct(boxes):
    # Prevent overlapping duplicates from occupying both exam slots.
    kept=[]
    for box in sorted(boxes,key=lambda r:-r[-1]):
        x,y,u,v=box[:4]
        if u<=x or v<=y:continue
        for other in kept:
            l,t,r,b=other[:4]
            shared=max(0,min(u,r)-max(x,l))*max(0,min(v,b)-max(y,t))
            if shared>=.60*((u-x)*(v-y)+(r-l)*(b-t)-shared):
                break
        else:
            kept.append(box)
            if len(kept)==2:break
    return kept

def supported(box, hints):
    """A weak V4 region can corroborate V8 but cannot start a detection alone."""
    l,t,r,b,score=box
    if score>=.40:
        return True
    for x,y,u,v,conf in hints:
        area=max(0,min(r,u)-max(l,x))*max(0,min(b,v)-max(t,y))
        union=(r-l)*(b-t)+(u-x)*(v-y)-area
        if conf>=.03 and union>0 and area>=.25*union:
            return True
    return False

def in_seat(box,seats):
    x,y,r,b=box[:4]
    cx,cy=(x+r)/2,(y+b)/2
    return any(l<=cx<=right and top<=cy<=bottom for l,top,right,bottom in seats)

def classroom_candidate(box, cut):
    # Only relax the calibrated classroom preset. Keep raw confidence intact.
    x,y,r,t,score=box
    return score>=cut or (abs(cut-.1)<1e-8 and score>=.04 and
                          r>x and (t-y)*540 >= 1.8*(r-x)*960)

def classroom_scan(model,frames,device,cut,seats=(),tracking=False):
    floor=cut*.30 if tracking else (.04 if abs(cut-.1)<1e-8 else cut)
    rows=infer(model,frames,device,floor)
    return [([b for b in row if (tracking or classroom_candidate(b,cut))
              and not in_seat(b,seats)],'V4') for row in rows]

def cascade(primary,secondary,frames,device,threshold,exam,strict=False,continuity=False,seats=(),distance=False):
    cut=PRIMARY if secondary is not None else threshold*(.5 if exam else 1)
    hints=infer(primary,frames,device,.03 if (strict or continuity) and secondary is not None else cut)
    if seats:hints=[[b for b in row if not in_seat(b,seats)] for row in hints]
    items=[[b for b in row if b[-1]>=cut] for row in hints]
    if distance:
        for i,row in enumerate(items):
            unique=[]
            for box in sorted(row,key=lambda b:-b[-1]):
                if not any(overlaps(box,old) for old in unique):unique.append(box)
            items[i]=unique
    labels=['V4']*len(items)
    if secondary is not None:
        unresolved=[i for i,v in enumerate(items) if not v or (distance and len(distinct(v))<2)]
        if unresolved:
            retry=infer(secondary,[frames[i] for i in unresolved],device,SECONDARY,*([1280] if distance else []))
            for i,boxes in zip(unresolved,retry,strict=True):
                if seats:boxes=[b for b in boxes if not in_seat(b,seats)]
                if strict:
                    boxes=[b for b in boxes if supported(b,hints[i])]
                if distance:
                    # A second proposal needs a distinct upright silhouette.
                    # Preserve the primary candidate even if V8 scores higher.
                    extra=[]
                    for box in boxes:
                        x,y,r,b,s=box
                        if b-y<.22 and (b-y)*540<2.1*(r-x)*960:continue
                        if items[i] or extra:
                            if s<.42 or b-y<.13 or (b-y)*540<2.1*(r-x)*960:continue
                        if any(overlaps(box,old) for old in items[i]+extra):continue
                        extra.append(box)
                    if items[i] and not extra:continue
                    labels[i]='V4+V8 zoom' if items[i] or not extra else 'V8 zoom'
                    items[i]=items[i]+extra
                    continue
                items[i]=boxes
                labels[i]='V8' if boxes else 'V4+V8'
        items=[distinct(boxes) for boxes in items]
        if continuity:
            # Only pass weak proposals to the track matcher after both models miss.
            # Never allow one to seed a new track.
            for i,row in enumerate(items):
                if not row:
                    items[i]=distinct([b for b in hints[i] if .055<=b[-1]<PRIMARY])
    return list(zip(items,labels,strict=True))
