"""Two generated camera feeds. Optional local checkpoints, no real inputs."""
import base64
import logging
import sqlite3
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from threading import Event, Lock, Thread
from time import monotonic

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from .feed_health import FeedHealth
from .sim_store import SimStore
from .classroom_worker import Session
from .confidence import confidence_display
from .timetable import ScheduledClass

router = APIRouter(prefix="/simulation")
DURATION = 1200
SPEED = 30
IST = timezone(timedelta(hours=5, minutes=30))


class GeneratedCamera:
    def __init__(self, present, outages=()):
        self.present = present
        self.outages = outages
        self.connected = False

    def connect(self, second):
        self.connected = not any(a <= second < b for a, b in self.outages)
        return self.connected

    def read(self, second):
        import numpy as np
        if not self.connected or any(a <= second < b for a, b in self.outages):
            self.connected = False
            raise ConnectionError
        frame = np.full((60, 120), 32, dtype=np.uint8)
        frame[0, :2] = (second % 100, second // 100)  # generated clock
        if self.present(second):
            x = 8 + second % 88
            frame[10:52, x:x+12] = 240
        return frame


class Room:
    def __init__(self, name, start, source):
        self.slot = ScheduledClass(name, "Demo", "Demo staff " + name, start,
                                   start + timedelta(seconds=DURATION))
        self.session = Session(self.slot, start, 1)
        self.source = source
        self.health = FeedHealth()
        self.retry_at = self.failures = self.retries = 0
        self.second = -1
        self.last_good = None
        self.evidence = {}
        self.snapshot = dict(room=name, health="Starting", second=0)

    def save(self, item):
        import cv2
        second, frame = item
        ok, image = cv2.imencode(".png", frame)
        if not ok:
            raise ValueError("Cannot encode synthetic evidence")
        key = str(second)
        self.evidence[key] = base64.b64encode(image).decode("ascii")
        return key

    def tick(self, second):
        if second <= self.second:
            return
        self.second = second
        at = self.slot.start + timedelta(seconds=second)
        health, presence, scores = "Reconnecting", "No data", []
        if second == DURATION:
            self.session.finish(at)
            health = "Complete"
        elif second >= self.retry_at:
            try:
                if not self.source.connected:
                    if self.failures:
                        self.retries += 1
                    if not self.source.connect(second):
                        raise ConnectionError
                frame = self.source.read(second)
                health = self.health.inspect(second, frame, second)
                if health != "Online":
                    self.source.connected = False
                    raise ConnectionError
            except ConnectionError:
                self.retry_at = second + 2 ** min(self.failures, 3)
                self.failures += 1
            else:
                self.failures = 0
                self.last_good = at.isoformat()
                health = "Online"
                # A bright marker is the fixture's only target. Score is synthetic.
                yes = bool(frame.max() > 200)
                presence = "YES" if yes else "NO"
                scores = [.95] if yes else []
                self.session.observe(at, yes, lambda: (second, frame), self.save)
        if health in ("Reconnecting","Stale","Frozen"):
            self.session.observe(at, None, None, None)
        summary = self.session.summary(second == DURATION)
        if health == "Reconnecting" and summary["status"] == "Awaiting teacher":
            summary["status"] = "No data"
        self.snapshot = dict(room=self.slot.room, second=second, health=health,
                             last_good=self.last_good, retries=self.retries,
                             presence=presence, confidence=confidence_display(scores),
                             summary=deepcopy(summary), evidence=dict(self.evidence))

    def run(self, stop, store):
        try:
            # Each source advances its own clock. Never send an outage as a NO.
            first = self.second + 1
            origin = monotonic() - first / SPEED
            for i in range(first, DURATION + 1):
                if stop.wait(max(0, origin + i / SPEED - monotonic())):
                    return
                before = self.snapshot.get("summary", {}).get("events", [])
                self.tick(i)
                if store and (i % 30 == 0 or i == DURATION or
                              before != self.snapshot["summary"]["events"]):
                    store.save(self.snapshot)
        except Exception:
            self.snapshot = dict(self.snapshot, health="Failed", presence="No data",
                                 confidence=confidence_display([]))


class Demo:
    def __init__(self):
        self.lock = Lock()
        self.rooms = []
        self.threads = []
        self.stop_event = Event()

        self.store = None
        self.unavailable = False

    def recover(self, path):
        self.store = SimStore(path)
        self.unavailable = False
        try:
            saved = self.store.load()
            if saved:
                start, positions = saved
                if (start.utcoffset() is None or not positions.keys() <= {'Sim A','Sim B'}
                        or any(type(t) is not int or not -1 <= t <= DURATION
                               for t in positions.values())):
                    raise ValueError("Invalid checkpoint")
                self.start(saved)
        except (sqlite3.Error, OSError, TypeError, ValueError, OverflowError):
            # Leave unreadable checkpoints in place for authorized recovery.
            self.unavailable = True
            self.store = None
            self.rooms = []
            logging.getLogger(__name__).warning("Simulation checkpoint unavailable")

    def shutdown(self):
        try:
            self.stop(clear=False)
        except (sqlite3.Error, OSError):
            logging.getLogger(__name__).warning("Simulation checkpoint write failed")

    def start(self, saved=None):
        with self.lock:
            if any(t.is_alive() for t in self.threads):
                raise HTTPException(409, "Simulation already running")
            start, positions = saved or (datetime.now(IST).replace(microsecond=0), {})
            if self.store and not saved:
                self.store.update(start)
            self.rooms = [
                Room("Sim A", start, GeneratedCamera(lambda t: 301 <= t < 540 or t >= 600)),
                Room("Sim B", start, GeneratedCamera(lambda t: t >= 330, [(120, 215)])),
            ]
            self.stop_event = Event()
            # Replay deterministic fixture ticks privately to reconstruct tracker state.
            for room in self.rooms:
                pos = positions.get(room.slot.room, -1)
                if not -1 <= pos <= DURATION:
                    raise ValueError("Invalid simulation checkpoint")
                for i in range(pos + 1):
                    room.tick(i)
            self.threads = [Thread(target=r.run, args=(self.stop_event,self.store), daemon=True)
                            for r in self.rooms]
            for thread in self.threads:
                thread.start()

    def stop(self, clear=True):
        with self.lock:
            self.stop_event.set()
            for thread in self.threads:
                thread.join()
            if self.store:
                if clear:
                    self.store.update()
                else:
                    for room in self.rooms:
                        if room.snapshot.get("summary") and room.snapshot["health"] != "Failed":
                            self.store.save(room.snapshot)
            self.rooms = []
            self.threads = []

    def status(self):
        with self.lock:
            return dict(running=any(t.is_alive() for t in self.threads),
                        speed=SPEED, rooms=[r.snapshot for r in self.rooms])


demo = Demo()


def available(action):
    if not demo.unavailable:
        try:
            return action()
        except (sqlite3.Error, OSError):
            pass
    raise HTTPException(503, "Simulation storage unavailable")


@router.get("")
def status():
    return JSONResponse(available(demo.status), headers={"Cache-Control": "no-store"})


@router.post("/start")
def start():
    available(demo.start)
    return {"started": True}


@router.post("/stop")
def stop():
    available(demo.stop)
    return {"stopped": True}
