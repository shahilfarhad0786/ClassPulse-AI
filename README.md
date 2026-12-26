<p align="center"><img width="180" src="showcase/classpulse.webp" alt="ClassPulse AI — Smart Class Analytics"></p>

# ClassPulse AI

**Teacher presence and class punctuality monitoring** · Md Shahil Farhad

A teacher steps out for a minute. A camera goes offline for five. Those events should produce different reports. ClassPulse tracks teacher presence against the timetable, confirms departures, and keeps missing footage separate from observed absence.

[**Open live demo**](https://darling-daffodil-2aafa6.netlify.app/) · [Run offline](#run-the-replay) · [Architecture](#how-it-works) · [Validation](#what-was-tested) · [Privacy](#privacy-and-limits)

![ClassPulse AI project overview and synthetic teacher presence example](portfolio/overview.png)

## Run the replay

Download and extract the source ZIP. Open [showcase/index.html](showcase/index.html) in a browser. The demo works offline without an account, Python, camera, or installation. The browser reads four sets of synthetic observations processed by the application's Python timing engine.

The classroom views are AI-generated still images. The tracking box is illustrative. The browser uses no live model or camera.

1. Click **Explore the demo**. In **Room 101**, select the early departure. Notice the ten-second delay between leaving and confirmation. Play forward to see the return.
2. Choose **Jump to end**. Detection covers 22 minutes of the period, below the 22m 30s requirement.
3. Switch to **Room 102**. Exactly 75% qualifies, even with a separate early departure alert.
4. Enable **Simulate camera outage**. Five minutes of missing footage leave the 75% result unresolved. Download the text report to inspect the calculation.

![Classroom replay with the event timeline and coverage summary](portfolio/dashboard.png)

[View the outage screenshot](portfolio/outage.png) · [Mobile homepage](portfolio/mobile.png) · [Mobile replay](portfolio/mobile-replay.png)

## How it works

The local application combines a React dashboard, a FastAPI service, SQLite storage, and independent camera workers. Teacher presence is an estimate within the configured teaching area. A timetable provides the scheduled name.

```mermaid
flowchart TD
  A[Authorized recording or local camera input] --> B[OpenCV and feed health]
  B --> C[YOLO11 teacher proposals and tracking]
  C --> D[Teaching zone and seat exclusions]
  D --> E[Present / absent / uncertain]
  B -->|Missing coverage| E
  F[Timetable] --> G[Period rules]
  E --> G
  G --> H[SQLite journal]
  H --> I[FastAPI and React reports]
  J[Scripted observations] --> G
  G --> K[Static demo traces]
```

| Component | Implementation |
| --- | --- |
| Live input | [Camera retries](backend/camera_input.py), [feed health](backend/feed_health.py), [isolated workers](backend/live_models.py) |
| Computer vision | [Teacher tracking](backend/teacher_track.py), [automatic seat exclusions](backend/auto_seats.py), [role checks](backend/role_checks.py) |
| Decisions | [Production session](backend/classroom_worker.py), [period monitor](backend/monitor.py), [departure tracker](backend/departure_tracker.py) |
| Recovery | [Live period journal](backend/live_journal.py), [scheduled rooms](backend/live_periods.py) |
| Interface | [React dashboard](frontend/src/App.jsx), [camera status](frontend/src/CameraBoard.jsx), [FastAPI](backend/main.py) |

## Timing rules

| Observation | Decision |
| --- | --- |
| Confirmed by 05:00 after the scheduled start | On time |
| After 05:00 through 15:00 | Late |
| No confirmed arrival by the 15-minute cutoff with sufficient coverage | Not attended |
| 10 continuous observed seconds of absence after presence | Confirm departure at the start of that absence |
| Departure more than five minutes before the end | Early departure. Retain the return time if the teacher comes back. |
| Detected for at least 75% of a fully covered period | Threshold met |
| Missing or ambiguous observations | Withhold affected decisions and show No data |

## Reproduce the rule tests

Use Python 3.11+ from the repository root. These tests use the standard library and generated observations.

```sh
python -B test_timing_edges.py
python -B test_validation_edges.py
python -B generate_showcase.py
```

To inspect the local application, use an isolated Python environment and the commands below. Building the dashboard requires Node.js and npm. The service binds to this computer only. Use a fresh checkout for testing.

```sh
python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
python -m backend.staff admin --role admin
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8010
```

Open http://127.0.0.1:8010 and choose **Two-room simulation** using the account you created. This source edition omits the institutional metrics panels, camera configuration, trained weights, and private files. The simulation uses scripted inputs. Open **Class Reports** as admin to review completed demo rooms separately from saved recordings. Clearing the simulation also clears its reports. Recorded and live neural inference require the original validated checkpoints, which are excluded.

## What was tested

| Local engineering check | Observed result |
| --- | --- |
| Full private build | 50 checks passed, including boundary tests, CPU and GPU exercises and the frontend build |
| Two local RTSP streams, CPU mode, 180 seconds after warm-up | 849 and 900 online observations. One channel reconnected after an induced outage while the other continued. |
| Scripted eight-hour timelines for two rooms | 16 saved periods, 24 unique alerts and 16 returns across one simulated restart |
| Static replay | Browser checks for the threshold, outage, alert timing, return, report download and mobile layout |

These are engineering checks on generated data. The eight-hour test advanced a simulated clock. The CPU test used a GPU-equipped laptop with CUDA disabled for inference. Startup frame drops occurred. The public source edition runs the rule tests above independently of the private model suite.

## Privacy and limits

The project monitors teacher presence only. It does not identify students or track their attendance. No classroom footage, evidence, accounts, model weights, or school schedules are distributed here. The static replay has no camera permissions, API calls, analytics or uploads.

First-bench false detections, distant teacher recall, legacy hardware compatibility and sustained classroom performance need authorized field validation. Treat alerts as review prompts. Keep the backend private. For a static host, publish only the contents of [showcase](showcase/).
