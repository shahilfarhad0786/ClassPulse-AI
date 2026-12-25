"""Class events on a recording clock. Each instance tracks one scheduled period."""
from datetime import timedelta

from .departure_tracker import DepartureTracker
from .end_status import classify_confirmed_departure
from .punctuality import classify_arrival


class PeriodMonitor:
    def __init__(self, slot, recording_start):
        self.slot = slot
        self.origin = recording_start
        self.previous = None
        self.pending = False
        self.complete_start = recording_start <= slot.start
        self.start_status = "Awaiting teacher"
        self.first = None
        self.tracker = DepartureTracker(timedelta(seconds=10), timedelta(seconds=3))
        self.events = []
        self.last_early = None
        self.last_present = None
        self.last_departure = None

    def report(self, status, event_time, confirmed_at, evidence):
        start_report = status in ("Late start", "Not attended")
        scheduled = self.slot.start if start_report else self.slot.end
        event = dict(
            report="Class Start Report" if start_report else "Early End Report",
            status=status, room=self.slot.room, period=self.slot.period,
            teacher=self.slot.assigned_teacher, scheduled=scheduled.isoformat(),
            actual=None if status == "Not attended" else event_time.isoformat(),
            minutes=None if status == "Not attended" else round(abs((event_time-scheduled).total_seconds())/60, 2),
            confirmed_at=confirmed_at.isoformat(), return_time=None,
            evidence_seconds=[round((t-self.origin).total_seconds(), 3) for t in evidence],
        )
        self.events.append(event)
        return event

    def observe(self, at, sample):
        slot = self.slot
        if at < slot.start:
            return
        cutoff = slot.start + timedelta(minutes=15)
        previous = self.previous
        if previous is not None and at <= previous:
            return
        pending = (sample.get("person_in_zone") or sample.get("checking")) and not sample.get("presence_confirmed")
        pending_cutoff = (at==cutoff and pending) or (self.pending and previous < cutoff < at)
        self.pending = bool(pending)
        if (sample.get("uncertain") or pending_cutoff) and at < slot.end:
            if self.start_status == "Awaiting teacher":
                self.start_status = "No data"
            self.previous = at
            self.tracker.observe(at, None)
            return
        # A confirmed sighting inside the grace period establishes on-time
        # presence even when the precise first arrival was unobserved.
        if (self.start_status == "No data" and sample["presence_confirmed"]
                and at <= slot.start + timedelta(minutes=5) and at < slot.end):
            self.start_status = "Started on time"
            self.first = at
        if self.start_status == "Awaiting teacher":
            if previous is None:
                self.complete_start &= at == slot.start
            elif previous < cutoff and at-previous > timedelta(seconds=3):
                self.complete_start = False
            if not self.complete_start:
                self.start_status = "No data"
            elif at <= cutoff and at < slot.end and sample["presence_confirmed"]:
                self.first = at
                self.start_status = classify_arrival(slot.start, at)
                if self.start_status == "Late start":
                    self.report(self.start_status, at, at, [at])
            elif at >= cutoff and cutoff <= slot.end:
                self.start_status = "Not attended"
                self.report(self.start_status, cutoff, at, [slot.start, min(at,slot.end)])
        self.previous = at
        if at >= slot.end:
            return
        present = sample["presence_confirmed"]
        if present:
            self.last_present = at
            if self.last_early and self.last_early["return_time"] is None:
                self.last_early["return_time"] = at.isoformat()
        observation = True if present else None if sample["person_in_zone"] or sample.get("checking") else False
        left = self.tracker.observe(at, observation)
        if left:
            self.last_departure = left
        if left and classify_confirmed_departure(slot.end, left) == "Ended early":
            self.last_early = self.report("Ended early", left, at, [left, at])
