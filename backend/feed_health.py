"""One health state and one bounded mailbox per live source."""
from hashlib import blake2s
from threading import Lock
from math import isfinite


def blank_signal(image):
    """Conservative check for near-uniform DVR loss screens with clock overlays."""
    import cv2
    import numpy as np
    if image is None or image.size == 0:
        return True
    height, width = image.shape[:2]
    x, y = width // 20, height // 10
    centre = image[y:height-y,x:width-x]
    sample = cv2.resize(centre, (64,36), interpolation=cv2.INTER_NEAREST)
    if sample.ndim == 3:
        sample = cv2.cvtColor(sample,cv2.COLOR_BGR2GRAY)
    # Ignore isolated compression noise or a small overlay on a solid field.
    low, high = np.percentile(sample,(1,99))
    return high-low <= 4


class FeedHealth:
    def __init__(self, timeout=3, frozen_after=5):
        self.timeout = timeout
        self.frozen_after = frozen_after
        self.last_stamp = self.last_arrival = self.changed = self.digest = None

    def inspect(self, stamp, pixels, now):
        if not isfinite(stamp) or (self.last_stamp is not None and stamp <= self.last_stamp):
            return "Stale"
        self.last_stamp = stamp
        digest = blake2s(pixels.tobytes(), digest_size=16).digest()
        if digest != self.digest:
            self.digest, self.changed = digest, now
        elif now - self.changed >= self.frozen_after:
            return "Frozen"
        self.last_arrival = now
        return "Online"

    def offline(self, now):
        return self.last_arrival is None or now - self.last_arrival > self.timeout


class Latest:
    """Never accumulate an unbounded queue while inference is busy."""
    def __init__(self):
        self.lock = Lock()
        self.item = None
        self.dropped = 0

    def put(self, packet):
        with self.lock:
            if self.item is not None:
                self.dropped += 1
            self.item = packet

    def take(self):
        with self.lock:
            packet, self.item = self.item, None
            return packet
