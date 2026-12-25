"""Offline OCR for two campus recorder layouts. Never infer a room from a camera ID."""
from collections import Counter
from datetime import datetime
from functools import lru_cache
import cv2
import numpy as np
from . import clock_font as font


def mask(bits, height, width):
    a = np.unpackbits(np.frombuffer(bytes.fromhex(bits), np.uint8))
    return a[:height*width].reshape(height, width).astype(np.float32)


def patterns(glyphs, h, w, scale):
    return {c: cv2.resize(mask(bits, h, w), (w*scale, h*scale),
                          interpolation=cv2.INTER_NEAREST) for c,bits in glyphs.items()}


SMALL = patterns(font.SMALL, 21, 11, 1)
LARGE = patterns(font.LARGE, 22, 7, 2)
ROOM = {c: cv2.resize(a, (18,56)) for c,a in LARGE.items()}
ROOM.update(patterns(font.ROOM,28,10,2))
B = mask(font.LETTERS['B'],28,10).repeat(2,0).repeat(2,1)
PREFIX = {c:mask(font.LETTERS[c],21,11) for c in 'CG'}


def score(a, x, y, template, invert=False):
    h,w = template.shape
    crop = a[y-1:y+h+1,x-1:x+w+1]
    if np.ptp(crop) < 50:
        return 0.
    corr = cv2.matchTemplate(crop, template, cv2.TM_CCOEFF_NORMED)
    return float(np.abs(corr).max() if invert else corr.max())


def digits(a, xs, y, templates, invert=False):
    chars = []
    for x in xs:
        ranking = sorted(((score(a,x,y,t,invert),c) for c,t in templates.items()),reverse=True)
        (best,c),(second,_) = ranking[:2]
        if best < .48 or best-second < .025:
            c = '?'
        chars.append(c)
    return ''.join(chars)


def decode(gray, wide):
    a = cv2.resize(gray,(960,1080 if wide else 1088)).astype(np.float32)
    if wide:
        xs = [634+16*i for i in (0,1,2,3,5,6,8,9,11,12,14,15,17,18)]
        raw = digits(a,xs,44,LARGE)
        fmt = '%Y%m%d%H%M%S'
    else:
        xs = [20,31,53,63,85,96,107,118,184,195,217,228,250,261]
        raw = digits(a,xs,63,SMALL,True)
        fmt = '%d%m%Y%H%M%S'
    if not raw.isdigit():
        return None
    try:
        stamp = datetime.strptime(raw,fmt)
    except ValueError:
        return None
    if not 2000 <= stamp.year <= 2099:
        return None
    room = camera = None
    if wide and score(a,22,972,B)>.72:
        number = digits(a,[56,76,96],972,ROOM)
        if number.isdigit():
            room = 'B-'+number
    if not wide:
        prefix = max((score(a,696,967,t,True),c) for c,t in PREFIX.items())
        if prefix[0]>.72:
            if prefix[1]=='G':
                number = digits(a,[718,729,740],967,SMALL,True)
                if number.isdigit():
                    room = 'G '+number
            else:
                number = digits(a,[773,784],967,SMALL,True)
                if number.isdigit():
                    camera = 'Camera '+number
    return stamp, room, camera


def consensus(values):
    counts = Counter(x for x in values if x)
    if len(counts)==1 and max(counts.values())>=2:
        return next(iter(counts))
    return None


def read_start(cap):
    """Read the exact first clock and check it against subsequent frames."""
    fps = cap.get(cv2.CAP_PROP_FPS)
    if not 1 <= fps <= 120:
        return {}
    readings = []
    step = round(fps)
    for i in range(3*step+1):
        if not cap.grab():
            break
        if i % step:
            continue
        ok, frame = cap.retrieve()
        if not ok:
            break
        gray = cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        if i==0:
            wide = True
            first = decode(gray,wide)
            if not first:
                wide = False
                first = decode(gray,wide)
            if not first:
                return {}
            row = first
        else:
            row = decode(gray,wide)
        if row:
            elapsed = (row[0]-first[0]).total_seconds()
            if 0 <= elapsed <= i/fps*3+1:
                readings.append((i/fps,elapsed,row[1],row[2]))
    if len(readings)<3 or readings[-1][1]<1:
        return {}
    real,clock,_,_ = readings[-1]
    return dict(start=first[0].isoformat(timespec='seconds'),
                room=consensus(r[2] for r in readings),
                camera=consensus(r[3] for r in readings),
                clock_warning=abs(real-clock)>1.25)


@lru_cache(maxsize=32)
def detect_overlay(path, size, modified_ns):
    """Cache only metadata for immutable uploads, never frames."""
    cap = cv2.VideoCapture(str(path))
    try:
        result = read_start(cap)
        # Some DVR exports skip time. Never stretch the whole timeline from two readings.
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        if result and frames > 0 and not result['clock_warning']:
            try:
                if cap.set(cv2.CAP_PROP_POS_FRAMES, int(frames)-1):
                    ok, frame = cap.read()
                    if ok:
                        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                        last = decode(gray,True) or decode(gray,False)
                        if last:
                            origin = datetime.fromisoformat(result['start'])
                            seconds = (last[0]-origin).total_seconds()
                            drift = seconds-(frames-1)/cap.get(cv2.CAP_PROP_FPS)
                            result['clock_warning'] = abs(drift)>3
            except (cv2.error, ValueError, OverflowError):
                pass
        return result
    except (cv2.error,ValueError,OverflowError):
        return {}
    finally:
        cap.release()

