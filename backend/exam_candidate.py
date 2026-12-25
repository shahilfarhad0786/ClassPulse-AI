"""Experimental exam-only recovery. Keep the production cascade unchanged."""
from .dual_detector import infer, distinct, PRIMARY, SECONDARY

def candidate(primary,secondary,frames,device):
    # Keep weak V4 boxes only when neither model found a strong candidate.
    # These must pass ExamTracks.update with PRIMARY before being counted.
    raw=infer(primary,frames,device,PRIMARY/2)
    strong=[distinct([box for box in boxes if box[-1]>=PRIMARY]) for boxes in raw]
    retry=[i for i,row in enumerate(strong) if not row]
    result=[(row,'V4') for row in strong]
    if retry:
        backup=infer(secondary,[frames[i] for i in retry],device,SECONDARY)
        for i,boxes in zip(retry,backup,strict=True):
            result[i]=(distinct(boxes),'V8') if boxes else (distinct(raw[i]),'V4+V8')
    return result
