"""Opt-in capture boundary. Never started by app import or dashboard startup."""
from dataclasses import dataclass
from datetime import datetime, UTC, timedelta
from threading import Event, Thread
from time import monotonic
from urllib.parse import urlsplit

from .feed_health import FeedHealth, Latest, blank_signal


def open_capture_card(index, *, authorized=False):
    """Only an explicitly selected Windows input, never enumerate or probe devices."""
    if authorized is not True:
        raise PermissionError("Capture disabled")
    if type(index) is not int or index < 0:
        raise ValueError("Select the approved capture card")
    import cv2
    return cv2.VideoCapture(index, cv2.CAP_DSHOW)


def open_rtsp(endpoint, *, authorized=False):
    """One explicitly approved, preconfigured read-only relay. No discovery."""
    if authorized is not True:
        raise PermissionError("Camera access disabled")
    import cv2
    try:
        parsed = urlsplit(endpoint)
        valid = (parsed.scheme == 'rtsp' and parsed.hostname and not parsed.username
                 and not parsed.password and not parsed.query and not parsed.fragment
                 and not any(c.isspace() for c in endpoint))
        if not valid:
            raise ValueError
        return cv2.VideoCapture(endpoint, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, 2500])
    except Exception:
        raise ConnectionError("Cannot open approved stream") from None


@dataclass(frozen=True)
class Observation:
    at: datetime
    image: object
    health: str
    generation: int


class CameraInput:
    """Dedicated capture thread. A reconnect or dropped frame breaks continuity."""
    def __init__(self, opener, *, clock=monotonic, origin=None):
        self.opener = opener
        self.clock = clock
        self.zero = clock()
        self.origin = origin or datetime.now(UTC)
        if self.origin.utcoffset() is None:
            raise ValueError("Expected timezone-aware origin")
        self.latest = Latest()
        self.watch = FeedHealth()
        self.stop = Event()
        self.thread = Thread(target=self._run, daemon=True)
        self.state = "Starting"
        self.generation = self.retries = 0
        self.last_drops = 0
        self.last_generation = 0

    def at(self, now):
        return self.origin + timedelta(seconds=now-self.zero)

    def start(self):
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread.ident is not None:
            self.thread.join(7)
            if self.thread.is_alive():
                raise TimeoutError("Capture did not stop")

    def _run(self):
        delay = 1
        while not self.stop.is_set():
            cap = None
            failure = "Reconnecting"
            try:
                cap = self.opener()
                if not cap.isOpened():
                    raise ConnectionError
                while not self.stop.is_set():
                    ok, image = cap.read()
                    if not ok or image is None:
                        break
                    now = self.clock()
                    if blank_signal(image):
                        # Keep reading the DVR. It can restore the channel without
                        # dropping the transport connection.
                        self.state = "No signal"
                        self.latest.put(Observation(self.at(now),None,self.state,self.generation))
                        continue
                    state = self.watch.inspect(now, image, now)
                    if state != "Online":
                        failure = state
                        break
                    self.state = state
                    self.latest.put(Observation(self.at(now),image,state,self.generation))
                    delay = 1
            except Exception:
                # Native errors may include private transport details.
                failure = "Reconnecting"
            finally:
                if cap is not None:
                    try:
                        cap.release()
                    except Exception:
                        pass
            if self.stop.is_set():
                break
            self.generation += 1
            self.state = failure
            self.latest.put(Observation(self.at(self.clock()),None,failure,self.generation))
            if self.stop.wait(delay):
                break
            self.retries += 1
            delay = min(8,delay*2)
        self.state = "Stopped"

    def poll(self):
        """None means no fresh sample yet. An image-less observation means No data."""
        packet = self.latest.take()
        now = self.clock()
        if self.stop.is_set():
            return Observation(self.at(now),None,"Stopped",self.generation)
        if packet is None:
            if self.watch.offline(now) and now-self.zero > self.watch.timeout:
                return Observation(self.at(now),None,"Offline",self.generation)
            return None
        dropped = self.latest.dropped
        interrupted = dropped != self.last_drops or packet.generation != self.last_generation
        self.last_drops, self.last_generation = dropped, packet.generation
        if packet.image is None:
            return packet
        if interrupted or (self.at(now)-packet.at).total_seconds()>self.watch.timeout:
            return Observation(packet.at,None,"Gap",packet.generation)
        return packet
