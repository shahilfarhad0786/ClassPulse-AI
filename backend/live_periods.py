"""Scheduled live processing. All inputs and inference dependencies are injected."""
from copy import deepcopy
from datetime import timedelta
from .classroom_worker import Session
from .auto_seats import AutoSeats
from .frame_layout import Layout
from .teacher_track import TeacherTrack
from .dual_detector import classroom_scan
from .confidence import confidence_display


class LiveTeacher:
    """Construct separately for every room and period. No persistent appearance data."""
    def __init__(self, model, device, people, role, seats=(), zone=(0,0,1,1), cut=.10, min_height=0):
        self.min_height=min_height
        self.model, self.device, self.cut = model, device, cut
        self.seats, self.zone = seats, zone
        self.guard = AutoSeats(people)
        self.track = TeacherTrack(people,seats)
        self.track.guard = self.guard
        self.track.role = role
        self.role = role

    def __call__(self, seconds, pixels):
        layout = Layout(pixels.shape[1],pixels.shape[0])
        frame = layout.prepare(pixels)
        self.track.zone = layout.project(self.zone)
        self.track.min_height = self.min_height*layout.fit()[3]/540
        self.track.seats = [layout.project(box) for box in self.seats]
        boxes,_ = classroom_scan(self.model,[frame],self.device,self.cut,self.track.seats,True)[0]
        self.guard.sample(seconds,frame)
        self.role.begin(seconds,frame,boxes)
        hits,source = self.track.update(seconds,frame,boxes,self.cut)
        self.guard.observe(seconds,hits)
        if not source.startswith("SSDLite"):
            self.role.remember(hits,max(.25,self.cut))
        scores = [item[0] for _,item in hits]
        if not scores and self.track.state == 'Ambiguous':
            return None,[]
        return bool(scores), scores


class ScheduledRoom:
    """Consume ordered observations, including explicit gaps and watchdog ticks."""
    def __init__(self, room, slots, make_detector, gap=1.5, save=None, journal=None):
        self.room = room
        self.slots = sorted((s for s in slots if s.room.casefold()==room.casefold()),
                            key=lambda s:s.start)
        if any(a.end>b.start for a,b in zip(self.slots,self.slots[1:])):
            raise ValueError("Overlapping room periods")
        if not 0 < gap <= 3:
            raise ValueError("Invalid sample gap")
        self.gap = gap
        self.make_detector = make_detector
        self.save = save or (lambda item: None)
        self.journal = journal
        self.checkpoint = None
        self.index = 0
        self.current = self.detector = self.last = self.last_good = None
        self.finished = []
        self.snapshot = dict(room=room,health="Starting",presence="No data",summary=None,completed=0)

    def reset_detector(self):
        reset=getattr(self.detector,"reset",None)
        if callable(reset):
            reset()
        self.detector=None

    def accept(self, packet):
        at = packet.at
        if at.utcoffset() is None:
            raise ValueError("Expected aware frame clock")
        if self.last is not None and at <= self.last:
            return
        if self.last and (at-self.last).total_seconds() > self.gap:
            self.reset_detector()
        self.last = at
        while self.index < len(self.slots):
            slot = self.slots[self.index]
            if at < slot.start:
                break
            if self.current is None:
                self.current = Session(slot,slot.start,self.gap)
                self.checkpoint = None
                if self.journal:
                    completed = self.journal.restore(self.current)
                    if completed:
                        self.finished.append(completed)
                        self.current = None
                        self.index += 1
                        continue
                    if self.current.prev and at <= self.current.prev[0]:
                        self.last = self.current.prev[0]
                        return
            if at < slot.end:
                break
            self.current.finish(at)
            if self.journal:
                self.journal.save(self.current, at, True)
            self.finished.append(deepcopy(self.current.summary(True)))
            self.reset_detector()
            self.current = None
            self.index += 1
        yes, scores = None, []
        health = packet.health
        if packet.image is not None and health == 'Online':
            self.last_good = at.isoformat()
        if self.current:
            sec = (at-self.current.s.start).total_seconds()
            if packet.image is not None and health == 'Online':
                try:
                    if self.detector is None:
                        self.detector = self.make_detector()
                    yes,scores = self.detector(sec,packet.image)
                except Exception:
                    health = "Inference unavailable"
                    yes,scores = None,[]
            checking = getattr(getattr(self.detector,'track',self.detector),'state',None)=='Checking'
            if health != 'Online':
                self.reset_detector()
            # Only a strongly downsampled copy can reach evidence storage.
            def evidence():
                import cv2
                return sec,cv2.resize(packet.image,(14,8),interpolation=cv2.INTER_AREA)
            self.current.observe(at,yes,evidence,self.save,checking)
            if self.journal:
                old = self.snapshot.get('summary') or {}
                monitor = self.current.m
                if (not self.checkpoint or (at-self.checkpoint).total_seconds()>=5 or
                        old.get('status')!=monitor.start_status or old.get('events')!=monitor.events):
                    self.journal.save(self.current,at)
                    self.checkpoint = at
        self.snapshot = dict(room=self.room,health=health,at=at.isoformat(),last_good=self.last_good,
                             presence='No data' if yes is None else 'YES' if yes else 'NO',
                             confidence=confidence_display(scores),
                             summary=deepcopy(self.current.summary()) if self.current else None,
                             completed=len(self.finished))

    def poll(self, camera):
        item = camera.poll()
        if item is not None:
            self.accept(item)
        return self.snapshot
