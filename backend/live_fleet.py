"""Single-process supervisor. No implicit devices or network discovery."""
from threading import Event, Thread
from time import monotonic


class Fleet:
    def __init__(self, channels):
        self.channels = {}
        for room,camera in channels:
            key = room.room.strip().casefold()
            if not key or key in self.channels:
                raise ValueError("Duplicate or empty camera room")
            self.channels[key] = room,camera
        self.stop_event = Event()
        self.threads = []
        self.failed = set()
        self.updated = {}

    def _consume(self, key, room, camera):
        try:
            while not self.stop_event.is_set():
                packet = camera.poll()
                if packet is None:
                    self.stop_event.wait(.01)
                    continue
                room.accept(packet)
                self.updated[key] = monotonic()
                if packet.health == "Offline":
                    self.stop_event.wait(.25)
        except Exception:
            self.failed.add(key)

    def start(self):
        if self.threads or self.stop_event.is_set():
            raise RuntimeError("Fleet already started or closed")
        try:
            for key,(room,camera) in self.channels.items():
                camera.start()
                thread=Thread(target=self._consume,args=(key,room,camera),daemon=True)
                thread.start()
                self.threads.append(thread)
        except Exception:
            self.close()
            raise

    def status(self):
        rows=[]
        for key,(room,camera) in self.channels.items():
            row=dict(room.snapshot,retries=camera.retries,dropped=camera.latest.dropped)
            stale = key in self.updated and monotonic()-self.updated[key] > 3
            if key in self.failed or stale or self.stop_event.is_set():
                state = "Stopped" if self.stop_event.is_set() else ("Failed" if key in self.failed else "Stale")
                row.update(health=state,presence="No data",confidence=None)
            if room.finished:
                row['latest_result']=room.finished[-1]
            rows.append(row)
        return rows

    def close(self):
        self.stop_event.set()
        failures=[]
        for room,camera in self.channels.values():
            try:
                camera.close()
            except Exception:
                failures.append(room.room)
        for thread in self.threads:
            thread.join(8)
        if failures or any(t.is_alive() for t in self.threads):
            raise RuntimeError("One or more live workers failed to stop")
