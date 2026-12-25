import argparse
import base64
import json
import math
import time
from functools import lru_cache
from pathlib import Path

import cv2


def video_frames(path: Path, sample_seconds=0.0, stop_seconds=None, *, fixed_grid=False):
    """Read in presentation order. Buffer short decoder reordering bursts only.

    Camera exports may emit a future frame ahead of several earlier frames.
    Keep the original timestamps and images paired. A real forward gap must
    remain visible to coverage accounting, even when the buffer is drained.
    """
    import heapq
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise ValueError("Cannot open the video. Choose a readable MP4 recording.")
        fps = capture.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(fps) or fps <= 0:
            raise ValueError("The recording has an invalid frame rate.")
        # At most 16 decoded images. Most frames pass through immediately.
        limit = min(16, max(3, math.ceil(fps) + 1))
        pending = []
        previous = None
        next_sample = 0.0
        frames = 0
        eof = False
        while True:
            if not eof:
                if capture.grab():
                    frames += 1
                    stamp = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
                    if not math.isfinite(stamp) or stamp < 0:
                        raise ValueError(f"Frame {frames} has an invalid timestamp.")
                    image = None
                    if stamp >= next_sample and (stop_seconds is None or stamp < stop_seconds):
                        ok, image = capture.retrieve()
                        if not ok or image is None:
                            raise ValueError(f"Cannot decode frame {frames}.")
                    heapq.heappush(pending, (stamp, frames, image))
                else:
                    eof = True
            while pending:
                timestamp, index, frame = pending[0]
                if not eof and len(pending) < limit:
                    if previous is None and timestamp > 0:
                        break
                    if previous is not None and timestamp - previous > 1.5 / fps:
                        break
                heapq.heappop(pending)
                if previous is not None and timestamp <= previous:
                    raise ValueError(
                        f"Frame {index} has a repeated or out-of-order timestamp "
                        "that cannot be recovered. Please check the original recording."
                    )
                previous = timestamp
                if stop_seconds is not None and timestamp >= stop_seconds:
                    return
                if timestamp >= next_sample:
                    if frame is None:
                        raise ValueError(f"Cannot decode frame {index}.")
                    yield timestamp, frame
                    next_sample = (math.floor(timestamp / sample_seconds) + 1) * sample_seconds if fixed_grid and sample_seconds else timestamp + sample_seconds
            if eof:
                break
        if frames == 0:
            raise ValueError("The recording contains no readable frames.")
    finally:
        capture.release()


def replay_video(path: Path) -> tuple[int, float]:
    for frames, (timestamp, _) in enumerate(video_frames(path), 1):
        if frames == 1:
            first_timestamp = timestamp
            started = time.perf_counter()
        target = started + (timestamp - first_timestamp)
        time.sleep(max(0, target - time.perf_counter()))
    return frames, time.perf_counter() - started


def detection_preview(frame, zone, detections):
    height, width = frame.shape[:2]
    scale = min(1, 480 / max(height, width))
    preview = cv2.resize(frame, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    h, w = preview.shape[:2]
    def rectangle(bounds, color, thickness):
        left, top, right, bottom = bounds
        cv2.rectangle(preview, (round(left*(w-1)), round(top*(h-1))),
                      (round(right*(w-1)), round(bottom*(h-1))), color, thickness)
    rectangle(zone, (255, 170, 0), 2)
    for box, counted in detections:
        rectangle(box, (0, 230, 40) if counted else (0, 165, 255), 3 if counted else 1)
    ok, jpeg = cv2.imencode(".jpg", preview, [cv2.IMWRITE_JPEG_QUALITY, 75])
    if not ok:
        raise ValueError("Could not render the detection preview.")
    return "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")


@lru_cache(maxsize=1)
def load_detector(weights, modified_ns, file_size, device='cpu'):
    """Reuse the loaded detector until its weights change."""
    import torch
    from torchvision.models.detection import ssdlite320_mobilenet_v3_large

    torch.set_num_threads(2)
    model = ssdlite320_mobilenet_v3_large(weights=None, weights_backbone=None)
    model.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
    model.eval()
    return model.to(device)


def _batches(source, count):
    """Keep at most one extra batch in flight while the GPU works."""
    from concurrent.futures import ThreadPoolExecutor
    from itertools import islice
    def read():
        items = []
        for stamp, frame in islice(source, count):
            small = cv2.resize(frame, (320, 320), interpolation=cv2.INTER_LINEAR)
            items.append((stamp, frame, cv2.cvtColor(small, cv2.COLOR_BGR2RGB)))
        return items
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(read)
        while batch := pending.result():
            pending = pool.submit(read)
            yield batch


def _infer(source, weights, stat, device, info):
    import torch
    import numpy as np
    import contextlib
    def predict(items, target):
        model = load_detector(weights.resolve(), stat.st_mtime_ns, stat.st_size, target)
        x = torch.from_numpy(np.stack([i[2] for i in items])).to(target)
        inputs = x.permute(0,3,1,2).float().div_(255)
        results = model(list(inputs.unbind()))
        return [torch.cat((r['boxes']/320, r['scores'][:,None], r['labels'][:,None]),1).cpu().tolist()
                for r in results]
    with contextlib.closing(source), contextlib.closing(_batches(source, 6 if device=='cuda' else 2)) as batches:
        for batch in batches:
            try:
                predictions = predict(batch,device)
            except RuntimeError:
                if device != 'cuda':
                    raise
                device = 'cpu'
                info['fallback'] = True
                predictions = predict(batch,device)
            info['device'] = device
            for (timestamp,frame,_), detections in zip(batch,predictions,strict=True):
                yield timestamp, frame, detections


def analyze_video(video, weights, sample_seconds, zone, min_height=0.30, stop_seconds=None, include_preview=False, info=None):
    """Emit ordered observations. Camera coordinates remain normalized."""
    import torch
    from contextlib import closing
    weights = Path(weights)
    stat = weights.stat()
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    source = video_frames(video, sample_seconds, stop_seconds)
    left, top, right, bottom = zone
    consecutive = 0
    previous = None
    with torch.inference_mode(), closing(_infer(source, weights, stat, device, info if info is not None else {})) as results:
        for timestamp, frame, predictions in results:
            matched_scores = []
            detections = []
            for *box, score, label in predictions:
                if label != 1 or score < .5:
                    continue
                x1, y1, x2, y2 = box
                center_x = (x1 + x2) / 2
                counted = left <= center_x <= right and top <= y2 <= bottom and y2 - y1 >= min_height
                if counted:
                    matched_scores.append(score)
                if include_preview:
                    detections.append((box, counted))
            if previous is not None and timestamp-previous > 3:
                consecutive = 0
            previous = timestamp
            consecutive = consecutive + 1 if matched_scores else 0
            sample = {
                "timestamp_seconds": round(timestamp, 3),
                "person_in_zone": bool(matched_scores),
                "zone_person_count": len(matched_scores),
                "presence_confirmed": consecutive >= 2,
                "person_confidence": round(max(matched_scores), 3) if matched_scores else None,
            }
            if include_preview:
                sample["preview_image"] = detection_preview(frame, zone, detections)
            yield sample


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Replay or analyze a recorded video.")
    parser.add_argument("video", type=Path, help="Path to the video file")
    parser.add_argument("--weights", type=Path, help="Enable analysis with local MobileNet SSDLite weights")
    parser.add_argument("--sample-seconds", type=float, default=2.0)
    parser.add_argument(
        "--zone", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
        default=(0.0, 0.69, 0.83, 1.0),
        help="Normalized teaching zone for the detected person's bottom-center point",
    )
    args = parser.parse_args()

    try:
        if args.weights is not None:
            if not math.isfinite(args.sample_seconds) or args.sample_seconds <= 0:
                parser.error("--sample-seconds must be positive and finite")
            left, top, right, bottom = args.zone
            if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                parser.error("--zone must be an ordered rectangle with coordinates between 0 and 1")
            for observation in analyze_video(args.video, args.weights, args.sample_seconds, args.zone):
                print(json.dumps(observation), flush=True)
        else:
            frames, elapsed = replay_video(args.video)
            print("Frames replayed:", frames)
            print(f"Replay time: {elapsed:.3f} seconds")
    except (ValueError, OSError, ImportError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")

