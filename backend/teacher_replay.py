"""Replay uploaded files with the same isolated teacher pipeline as scheduled feeds."""
from datetime import timedelta
from threading import BoundedSemaphore
from .feed_health import blank_signal
from .live_models import Channel, Inference
from .replay import video_frames


_capacity=BoundedSemaphore(2)


def teacher_samples(path, origin, slots, zone, seats):
    if not _capacity.acquire(blocking=False):
        raise RuntimeError("Two teacher replays are already running")
    try:
        yield from _samples(path,origin,slots,zone,seats)
    finally:
        _capacity.release()


def _samples(path, origin, slots, zone, seats):
    channel=Channel("Replay",None,seats,zone.bounds(),zone.min_height)
    model=Inference(channel)
    last=previous_slot=None
    try:
        model.start()
        model.ready()
        for t,frame in video_frames(path,2,fixed_grid=True):
            at=origin+timedelta(seconds=t)
            current=next((slot for slot in slots if slot.start<=at<slot.end),None)
            if last is not None and (t-last>3 or previous_slot!=current):
                model.reset()
            previous_slot,last=current,t
            if blank_signal(frame):
                model.reset()
                present,scores=None,[]
            else:
                present,scores=model(t,frame)
            yield dict(timestamp_seconds=round(t,6),person_in_zone=bool(scores),
                       zone_person_count=len(scores),presence_confirmed=bool(present),
                       checking=model.state=="Checking",uncertain=present is None,
                       person_confidence=max(scores) if scores else None)
    finally:
        model.close()
