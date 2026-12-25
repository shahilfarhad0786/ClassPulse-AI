"""Optional per-room model process. No camera openers, credentials or stored images."""
from dataclasses import dataclass
from multiprocessing import get_context
from time import monotonic
from .live_fleet import Fleet
from .live_periods import ScheduledRoom


@dataclass(frozen=True)
class Channel:
    room: str
    source: object
    seats: tuple = ()
    zone: tuple = (0,0,1,1)
    min_height: float = 0

    def __post_init__(self):
        if not self.room.strip() or len(self.seats)>8 or not 0<=self.min_height<=1:
            raise ValueError("Invalid room or mask count")
        for left,top,right,bottom in (*self.seats,self.zone):
            if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                raise ValueError("Expected normalized source coordinates")


def _serve(pipe, seats, zone, min_height, cpu, rooms):
    # The detector installs a process-wide network guard. Never run in FastAPI.
    import os
    from tempfile import TemporaryDirectory
    from .classroom_worker import detector, ROOT
    from .role_checks import Role
    from .pilot_worker import person_detector
    from .live_periods import LiveTeacher
    with pipe, TemporaryDirectory() as scratch:
        os.environ.update(CLASSPULSE_TEST_CONFIG=scratch,MPLCONFIGDIR=scratch)
        if cpu:
            os.environ["CUDA_VISIBLE_DEVICES"]="-1"
        try:
            model,device=detector()
            if device=='cpu' and rooms>1:
                import torch
                torch.set_num_threads(max(1,min(4,(os.cpu_count() or 4)//(2*rooms))))
            people,_=person_detector(device)
            role=Role(ROOT,device)
            tracker=None
            pipe.send(("GPU" if device==0 else "CPU",role.status))
            while True:
                request=pipe.recv()
                if request is None:
                    return
                if request=="reset":
                    tracker=None
                    role.fresh()
                    continue
                seconds,pixels=request
                if tracker is None:
                    tracker=LiveTeacher(model,device,people,role,seats,zone,min_height=min_height)
                present,scores=tracker(seconds,pixels)
                pipe.send((present,scores,tracker.track.state,role.status))
                del pixels,request
        except (EOFError,BrokenPipeError):
            return
        except Exception:
            # Do not send native errors or paths over the status channel.
            try:
                pipe.send(None)
            except OSError:
                pass


class Inference:
    """One consumer, one private pipe, at most one inference in flight."""
    def __init__(self, channel):
        self.seats, self.zone = channel.seats, channel.zone
        self.min_height=channel.min_height
        self.process = self.pipe = None
        self.device = self.pose = None
        self.retry_at = 0
        self.cpu = False
        self.rooms = 1
        self.state = 'Searching'

    def start(self):
        context=get_context('spawn')
        self.pipe, remote=context.Pipe()
        self.process=context.Process(target=_serve,args=(remote,self.seats,self.zone,self.min_height,self.cpu,self.rooms),
                                     daemon=True)
        try:
            self.process.start()
            self.started=monotonic()
        finally:
            remote.close()

    def receive(self, timeout):
        if not self.pipe.poll(timeout):
            raise TimeoutError("Live inference timeout")
        result=self.pipe.recv()
        if result is None:
            raise RuntimeError("Live model unavailable")
        return result

    def ready(self):
        if self.device is None:
            self.device,self.pose=self.receive(90)

    def session(self):
        if monotonic()<self.retry_at:
            raise RuntimeError("Retry pending")
        if self.process is None:
            self.start()
        return self

    def reset(self):
        self.state='Searching'
        if self.pipe is not None and self.device is not None:
            try:
                self.pipe.send("reset")
            except OSError:
                self.close()

    def __call__(self,seconds,pixels):
        if self.device is None and not self.pipe.poll(0):
            if monotonic()-self.started < 90:
                raise RuntimeError("Live model warming up")
            self.close()
            self.cpu=True
            self.retry_at=monotonic()+5
            raise TimeoutError("Live model startup timeout")
        try:
            self.ready()
            self.pipe.send((seconds,pixels))
            present,scores,self.state,self.pose=self.receive(4)
            return present,scores
        except (OSError,EOFError,RuntimeError,TimeoutError):
            self.close()
            self.cpu=True
            self.retry_at=monotonic()+5
            raise

    def close(self):
        if self.pipe is not None:
            try:
                self.pipe.send(None)
            except OSError:
                pass
            self.pipe.close()
        if self.process is not None and self.process.pid is not None:
            self.process.join(2)
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(3)
            self.process.close()
        self.pipe=self.process=self.device=self.pose=None


class ModelFleet(Fleet):
    """Explicit local composition. Sources must already be approved by the operator."""
    def __init__(self, channels, slots, journal=None):
        slots=list(slots)
        pairs=[]
        self.workers=[]
        for channel in channels:
            worker=Inference(channel)
            room=ScheduledRoom(channel.room,slots,worker.session,journal=journal)
            if not room.slots:
                raise ValueError("Missing room timetable")
            self.workers.append(worker)
            pairs.append((room,channel.source))
        super().__init__(pairs)
        for worker in self.workers:
            worker.rooms=len(pairs)

    def start(self):
        if self.threads or self.stop_event.is_set():
            raise RuntimeError("Fleet already started or closed")
        try:
            for worker in self.workers:
                worker.start()
            super().start()
        except Exception:
            for worker in self.workers:
                worker.close()
            raise

    def status(self):
        rows=super().status()
        for row,worker in zip(rows,self.workers,strict=True):
            row.update(device=worker.device,pose=worker.pose)
        return rows

    def close(self):
        try:
            super().close()
        finally:
            for worker in self.workers:
                worker.close()
