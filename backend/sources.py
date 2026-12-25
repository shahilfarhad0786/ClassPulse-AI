"""Timestamped inputs. Offsets are source seconds, never inference completion time."""
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Iterator, Protocol, Any


@dataclass(frozen=True)
class Frame:
    seconds: float
    pixels: Any

    def __post_init__(self):
        if not isfinite(self.seconds) or self.seconds < 0 or self.pixels is None:
            raise ValueError("Invalid source frame")


class Source(Protocol):
    def frames(self) -> Iterator[Frame]: ...


@dataclass
class LocalVideo:
    path: Path
    interval: float = 0
    fixed_grid: bool = False

    def frames(self):
        from .replay import video_frames
        if not isinstance(self.path, Path) or self.path.suffix.lower() != '.mp4' or not self.path.is_file():
            raise ValueError("A local MP4 is required")
        for stamp, image in video_frames(self.path, self.interval, fixed_grid=self.fixed_grid):
            yield Frame(stamp, image)


@dataclass
class GeneratedVideo:
    count: int
    fps: int
    variant: int = 0

    def frames(self):
        """Procedural room with benches, a board, a clock and a moving test silhouette."""
        import cv2
        import numpy as np
        if self.fps <= 0 or self.count <= 0:
            raise ValueError("Invalid generated video")
        base = np.full((540,960,3), (207,221,231), np.uint8)
        cv2.rectangle(base,(120,36),(820,228),(61,79,46),-1)
        for y in (370,458):
            for x in range(20,920,156):
                cv2.rectangle(base,(x,y),(x+124,y+36),(72,112,142),-1)
        for i in range(self.count):
            image = base.copy()
            x = 175 + (i * 13 + 210 * self.variant) % 580
            colour = (110,60,45) if self.variant else (45,60,150)
            cv2.circle(image,(x,128),19,(100,149,171),-1)
            cv2.rectangle(image,(x-29,149),(x+29,251),colour,-1)
            for dx in (-16,16):
                cv2.line(image,(x+dx,251),(x+dx,347),(55,45,45),15)
            cv2.putText(image, f"SYNTHETIC {self.variant} / {i}", (12,25),0,.65,(25,35,44),2)
            yield Frame(i / self.fps, image)


def ordered(source: Source):
    previous = -1
    for frame in source.frames():
        if frame.seconds <= previous:
            raise ValueError("Stale source timestamp")
        previous = frame.seconds
        yield frame
