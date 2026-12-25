from fastapi import Depends, Query, Request
from typing import Annotated, Literal
from . import live_sim, staff, camera_zone, analysis_jobs, pilot, classroom
import hashlib
import csv
import json
import time
from fastapi.responses import StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from .monitor import PeriodMonitor
from dataclasses import asdict
from tempfile import NamedTemporaryFile
import os
from datetime import timedelta
from pathlib import Path
from threading import Lock
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI, HTTPException
from pydantic import AwareDatetime, BaseModel, Field

from .database import get_recording, initialize_database, save_recording
from .departure_tracker import DepartureTracker
from .end_status import classify_confirmed_departure
from .observation_time import summarize_intervals
from .punctuality import classify_arrival
from .timetable import ScheduledClass
from .timetable_csv import load_timetable
from .uploads import UPLOAD_DIR, router as uploads_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()
    staff.setup()
    camera_zone.setup()
    stop, thread = analysis_jobs.start(process_analysis_job)
    try:
        live_sim.demo.recover(UPLOAD_DIR.parent / "simulation-v1.sqlite3")
        fleet = getattr(app.state, "live_fleet", None)
        if fleet is not None:
            fleet.start()
        yield
    finally:
        live_sim.demo.shutdown()
        classroom.shutdown()
        await pilot.shutdown()
        stop.set()
        thread.join()
        if getattr(app.state, "live_fleet", None) is not None:
            app.state.live_fleet.close()


app = FastAPI(title="ClassPulse AI", lifespan=lifespan, dependencies=[Depends(staff.authorize)])
@app.middleware("http")
async def local_headers(request,call_next):
    response=await call_next(request)
    response.headers["Content-Security-Policy"]=("default-src 'self'; connect-src 'self'; img-src 'self' data: blob:; "
        "media-src 'self' blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'")
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["Cross-Origin-Resource-Policy"]="same-origin"
    if request.url.path.startswith(('/simulation','/camera-board','/live-board','/classroom','/videos','/history','/account')):
        response.headers['Cache-Control']='private, no-store'
    return response

app.post('/session/login')(staff.sign_in)
app.post('/session/logout')(staff.sign_out)
app.include_router(uploads_router)
app.include_router(camera_zone.router)
app.include_router(pilot.router)
app.include_router(classroom.router)
app.include_router(live_sim.router)
from . import precision
app.include_router(precision.router)
analysis_lock = Lock()
analysis_progress = {}
analysis_speed = {}
SpeedMode = Literal["fast", "balanced", "detailed"]
INTERVALS = {"fast": 2.5, "balanced": 2.0, "detailed": 1.0}


class RecordingDetails(BaseModel):
    room: str = Field(min_length=1, max_length=100)
    recording_started_at: AwareDatetime


@app.get("/camera-board")
def camera_board(request: Request):
    from fastapi.responses import JSONResponse
    fleet = getattr(request.app.state, "live_fleet", None)
    return JSONResponse(fleet.status() if fleet else [],headers={"Cache-Control":"private, no-store"})


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "ClassPulse AI"}


@app.get("/videos/{video_id}/metadata")
def recording_defaults(video_id: UUID):
    """Propose editable camera values. Existing labels change only via PUT."""
    from datetime import timezone
    from .overlay import detect_overlay

    path = UPLOAD_DIR / f"{video_id.hex}.mp4"
    if not path.is_file():
        raise HTTPException(404, "Recording not found.")
    saved = get_recording(video_id.hex)
    ist = timezone(timedelta(hours=5, minutes=30))
    stat = path.stat()
    return {
        "saved": {
            "room": saved[0],
            "start": saved[1].astimezone(ist).replace(tzinfo=None).isoformat(timespec="seconds"),
        } if saved else None,
        "camera": detect_overlay(path, stat.st_size, stat.st_mtime_ns),
    }


@app.put("/videos/{video_id}/metadata")
def update_recording_details(video_id: UUID, details: RecordingDetails):
    key = video_id.hex
    if not (UPLOAD_DIR / f"{key}.mp4").is_file():
        raise HTTPException(status_code=404, detail="Uploaded video not found.")

    try:
        save_recording(key, details.room, details.recording_started_at)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    return {"video_id": key, "room": details.room.strip(), "saved": True}


@app.get("/videos/{video_id}/analysis/progress")
def current_analysis_progress(video_id: UUID):
    return {"processed_seconds": analysis_progress.get(video_id.hex)}


@app.post("/videos/{video_id}/analysis")
def analyze_recording(video_id: UUID, mode: SpeedMode = "balanced"):
    return run_analysis(video_id, preview=False, mode=mode)


@app.post("/videos/{video_id}/preview")
def preview_recording(video_id: UUID, seconds: Annotated[int, Query(ge=1, le=60)] = 60, mode: SpeedMode = "balanced"):
    return run_analysis(video_id, preview=True, preview_seconds=seconds, mode=mode)


def model_weights():
    default = Path(__file__).resolve().parents[1] / "models" / "ssdlite320_mobilenet_v3_large_coco-a79551df.pth"
    return Path(os.environ.get("CLASSPULSE_MODEL_WEIGHTS", str(default)))


def analysis_signature(video_id, mode="balanced"):
    zone = camera_zone.read(video_id)
    weights = model_weights()
    if not weights.is_file():
        raise HTTPException(503, "MobileNet weights file is missing.")
    stat = weights.stat()
    schedule = timetable_path()
    inputs = ["ssdlite-zone-v3", video_id.hex, zone.model_dump(), get_recording(video_id.hex),
              str(weights.resolve()), stat.st_size, stat.st_mtime_ns,
              hashlib.sha256(schedule.read_bytes()).hexdigest() if schedule.is_file() else None]
    return mode + ":" + hashlib.sha256(json.dumps(inputs, default=str, sort_keys=True).encode()).hexdigest()


@app.post("/videos/{video_id}/jobs")
def queue_analysis(video_id: UUID, mode: SpeedMode = "balanced"):
    state = analysis_jobs.submit(video_id.hex, analysis_signature(video_id, mode))
    if state == "conflict":
        raise HTTPException(409, "Settings changed during an active analysis. Retry when it finishes.")
    return {"video_id": video_id.hex, "state": state}


@app.get("/analysis-jobs")
def list_analysis_jobs():
    rows = analysis_jobs.list_jobs()
    for row in rows:
        row["speed"] = analysis_speed.get(row["video_id"]) if row["state"] == "running" else None
        row["processed_seconds"] = analysis_progress.get(row["video_id"]) if row["state"] == "running" else None
    return rows


@app.get("/videos/{video_id}/jobs/result")
def job_result(video_id: UUID):
    payload = analysis_jobs.result(video_id.hex)
    if payload is None:
        raise HTTPException(404, "No completed analysis yet.")
    return payload


def process_analysis_job(video, signature, stop):
    video_id = UUID(video)
    if ":" not in signature:
        signature = "balanced:" + signature
    mode = signature.split(":",1)[0]
    if mode not in INTERVALS:
        raise ValueError("Unknown analysis mode")
    if analysis_signature(video_id, mode) != signature:
        raise ValueError("Recording settings changed. Start analysis again.")
    payload = run_analysis(video_id, preview=False, stop=stop, mode=mode)
    if analysis_signature(video_id, mode) != signature:
        raise ValueError("Recording settings changed. Start analysis again.")
    payload["start_assessment"] = saved_assessment(video, payload["observations"])
    return payload


def run_analysis(video_id: UUID, preview: bool, stop=None, preview_seconds=60, mode="balanced"):
    path = UPLOAD_DIR / f"{video_id.hex}.mp4"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Uploaded video not found.")

    weights = model_weights()
    if not weights.is_file():
        raise HTTPException(status_code=503, detail="MobileNet weights file is missing.")

    if not analysis_lock.acquire(blocking=stop is not None):
        raise HTTPException(status_code=503, detail="Another video is being analyzed. Retry shortly.")
    try:
        analysis_progress[video_id.hex] = 0
        from .replay import analyze_video

        zone = camera_zone.read(video_id)
        observations = []
        started = time.monotonic()
        info = {"mode": mode, "interval": INTERVALS[mode]}
        for sample in analyze_video(path, weights, INTERVALS[mode], zone.bounds(), zone.min_height,
                                    stop_seconds=preview_seconds if preview else None, include_preview=preview, info=info):
            observations.append(sample)
            analysis_speed[video_id.hex] = round(sample["timestamp_seconds"]/max(.01,time.monotonic()-started),1)
            analysis_progress[video_id.hex] = sample["timestamp_seconds"]
            if stop is not None and stop.is_set():
                raise InterruptedError()
        assessment = None if preview or stop is not None else saved_assessment(video_id.hex, observations)
    except InterruptedError:
        raise
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except (OSError, ImportError, RuntimeError) as error:
        raise HTTPException(status_code=503, detail="Video analysis is unavailable.") from error
    finally:
        analysis_speed.pop(video_id.hex, None)
        analysis_progress.pop(video_id.hex, None)
        analysis_lock.release()

    return {
        "video_id": video_id.hex,
        "observations": observations,
        "processing": {**info, "elapsed_seconds": round(time.monotonic()-started,2)},
        "start_assessment": assessment,
    }


def assess_start(video_id: str, observations: list[dict]) -> dict:
    recording = get_recording(video_id)
    if recording is None:
        return {"status": "Save recording details"}
    room, recording_start = recording


    try:
        timetable = load_timetable(timetable_path())
    except (OSError, ValueError):
        return {"status": "Timetable unavailable"}

    if not observations:
        return {"status": "Insufficient footage"}

    def observed_at(sample):
        return recording_start + timedelta(seconds=sample["timestamp_seconds"])

    first = observed_at(observations[0])
    last = observed_at(observations[-1])
    matches = [
        session for session in timetable
        if session.room.casefold() == room.casefold()
        and session.start <= last and first < session.end
    ]
    if not matches:
        return {"status": "No matching timetable class"}
    if len(matches) > 1:
        return {"status": "Recording overlaps multiple timetable classes"}

    session = matches[0]
    result = {
        "period": session.period,
        "scheduled_start": session.start.isoformat(),
        "first_confirmed_at": None,
        "status": "Insufficient footage",
    }
    samples = [(observed_at(sample), sample) for sample in observations]
    result["end_assessment"] = assess_end(session, samples)
    result["presence_summary"] = assess_presence(session, samples)
    monitor = PeriodMonitor(session, recording_start)
    for at, sample in samples:
        monitor.observe(at, sample)
    result["events"] = monitor.events
    result["status"] = "No data" if monitor.start_status == "Awaiting teacher" and last >= session.end else monitor.start_status
    if monitor.first:
        result["first_confirmed_at"] = monitor.first.isoformat()
    if monitor.last_early:
        result["end_assessment"].update(status="Ended early", departure_observed_at=monitor.last_early["actual"])
    elif result["presence_summary"]["missing_minutes"] > 0:
        result["end_assessment"]["status"] = "No data"
    elif last >= session.end and monitor.last_present and monitor.last_present >= session.end - timedelta(minutes=5):
        result["end_assessment"]["status"] = "Ended on time"
    return result


def assess_end(session, samples):
    result = {
        "status": "Insufficient footage",
        "scheduled_end": session.end.isoformat(),
    }
    if samples[-1][0] < session.end:
        return result

    max_gap = timedelta(seconds=3)
    tracker = DepartureTracker(confirmation=timedelta(seconds=10), max_gap=max_gap)
    departed_at = None
    last_in_class = None
    observed_presence = False
    for at, sample in samples:
        if at < session.start:
            continue
        if at > session.end:
            break
        if last_in_class is not None and at - last_in_class > max_gap:
            departed_at = None
            observed_presence = False
        last_in_class = at
        if sample.get("uncertain"):
            tracker.observe(at,None)
            departed_at = None
            observed_presence = False
            continue
        if sample["person_in_zone"] or sample.get("checking"):
            departed_at = None
        observed_presence = observed_presence or sample["presence_confirmed"]
        present = True if sample["presence_confirmed"] else None if sample["person_in_zone"] or sample.get("checking") else False
        departure = tracker.observe(at, present)
        if departure is not None:
            departed_at = departure

    if last_in_class is None or session.end - last_in_class > max_gap:
        return result
    if departed_at is not None:
        result["status"] = classify_confirmed_departure(session.end, departed_at)
        result["departure_observed_at"] = departed_at.isoformat()
    elif observed_presence:
        result["status"] = "No final departure confirmed"
    return result


def assess_presence(session, samples):
    intervals = []
    for (at, sample), (next_at, _) in zip(samples, samples[1:]):
        if sample.get("uncertain") or next_at - at > timedelta(seconds=3):
            continue
        left = max(at, session.start)
        right = min(next_at, session.end)
        if left < right:
            intervals.append((left, right, sample["presence_confirmed"]))

    summary = summarize_intervals(session.start, session.end, intervals)
    scheduled = (session.end - session.start).total_seconds() / 60
    detected = summary["detected_minutes"]
    missing = summary["missing_minutes"]
    summary["coverage_percent"] = 100 * (scheduled - missing) / scheduled
    summary["class_presence_percent"] = 100 * detected / scheduled if missing == 0 else None
    return summary


timetable_lock = Lock()


class TimetableSlot(BaseModel):
    room: str = Field(min_length=1, max_length=100, pattern=r"\S")
    period: str = Field(min_length=1, max_length=100, pattern=r"\S")
    assigned_teacher: str = Field(min_length=1, max_length=100, pattern=r"\S")
    start: AwareDatetime
    end: AwareDatetime


def timetable_path():
    default = Path(__file__).resolve().parent.parent / "docs/planning/demo_timetable.csv"
    return Path(os.environ.get("CLASSPULSE_TIMETABLE", str(default)))


@app.get("/timetable")
def list_timetable():
    try:
        return sorted(load_timetable(timetable_path()), key=lambda slot: (slot.start, slot.room))
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=503, detail="Timetable unavailable.") from error


@app.post("/timetable", status_code=201)
def add_timetable_slot(details: TimetableSlot):
    try:
        slot = ScheduledClass(
            details.room.strip(), details.period.strip(), details.assigned_teacher.strip(),
            details.start, details.end,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    path = timetable_path()
    with timetable_lock:
        temp_path = None
        try:
            existing = load_timetable(path)
            if any(item.room.casefold() == slot.room.casefold()
                   and item.start < slot.end and slot.start < item.end for item in existing):
                raise HTTPException(status_code=409, detail="This room already has an overlapping slot.")
            with NamedTemporaryFile(
                mode="w", dir=path.parent, encoding="utf-8-sig", newline="", delete=False,
            ) as output:
                temp_path = Path(output.name)
                writer = csv.DictWriter(output, fieldnames=tuple(asdict(slot)))
                writer.writeheader()
                for item in [*existing, slot]:
                    row = asdict(item)
                    row.update(start=item.start.isoformat(), end=item.end.isoformat())
                    writer.writerow(row)
            temp_path.replace(path)
        except (OSError, ValueError) as error:
            raise HTTPException(status_code=503, detail="Could not update the timetable.") from error
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
    return slot

@app.get("/videos/{video_id}/evidence")
def evidence(video_id: UUID, seconds: float):
    import math
    import cv2

    if not math.isfinite(seconds) or seconds < 0:
        raise HTTPException(422, "Invalid video time.")
    cap = cv2.VideoCapture(str(UPLOAD_DIR / f"{video_id.hex}.mp4"))
    try:
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_POS_MSEC, seconds * 1000)
            ok, frame = cap.read()
            if ok:
                ok, jpg = cv2.imencode(".jpg", frame)
                if ok:
                    return Response(jpg.tobytes(), media_type="image/jpeg")
        raise HTTPException(404, "Evidence frame unavailable.")
    finally:
        cap.release()


@app.get("/videos/{video_id}/live")
def live(video_id: UUID):
    return teacher_replay(video_id,[])


@app.post("/videos/{video_id}/live")
def live_with_masks(video_id: UUID, options: classroom.Options):
    return teacher_replay(video_id,options.seats)


def teacher_replay(video_id, seats):
    from .teacher_replay import teacher_samples

    recording = get_recording(video_id.hex)
    path = UPLOAD_DIR / f"{video_id.hex}.mp4"
    if not recording or not path.is_file():
        raise HTTPException(422, "Upload a recording and save its room and start time first.")
    room, origin = recording
    monitors = [PeriodMonitor(slot, origin) for slot in list_timetable()
                if slot.room.casefold() == room.casefold() and slot.end > origin]
    zone = camera_zone.read(video_id)
    def stream():
        samples = []
        try:
            clock = None
            for sample in teacher_samples(path,origin,[m.slot for m in monitors],zone,seats):
                offset = sample["timestamp_seconds"]
                if clock is None:
                    clock = time.monotonic() - offset
                time.sleep(max(0, clock + offset - time.monotonic()))
                at = origin + timedelta(seconds=offset)
                samples.append(sample)
                for monitor in monitors:
                    monitor.observe(at, sample)
                active = [m for m in monitors if m.slot.start <= at < m.slot.end]
                status = active[0].start_status if len(active) == 1 else "No unique active slot"
                reports = [event for m in monitors for event in m.events]
                yield json.dumps(dict(sample=sample, status=status, reports=reports)) + "\n"
            yield json.dumps(dict(done=True, assessment=saved_assessment(video_id.hex, samples))) + "\n"
        except EOFError:
            yield json.dumps(dict(error="Teacher replay worker stopped")) + "\n"
        except (ValueError, RuntimeError, OSError) as error:
            yield json.dumps(dict(error=str(error))) + "\n"
    return StreamingResponse(stream(), media_type="application/x-ndjson")


def saved_assessment(video, observations):
    result = assess_start(video, observations)
    recording = get_recording(video)
    if recording:
        staff.save_history(video, recording[0], result)
    return result


@app.get("/account")
def account(request: Request):
    return {"role": request.state.role, "room": request.state.room}


@app.get("/history")
def report_history(request: Request):
    return staff.history(request.state.role, request.state.room)


dashboard = Path(__file__).resolve().parents[1] / "frontend/dist"
if dashboard.is_dir():
    app.mount("/", StaticFiles(directory=dashboard, html=True), name="dashboard")


