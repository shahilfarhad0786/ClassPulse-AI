"""Camera framing settings stored with each uploaded recording."""
from contextlib import closing
import sqlite3
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from .database import DB_PATH
from .uploads import UPLOAD_DIR

router = APIRouter()


class CameraZone(BaseModel):
    left: float = Field(default=0, ge=0, le=1)
    top: float = Field(default=.69, ge=0, le=1)
    right: float = Field(default=.83, ge=0, le=1)
    bottom: float = Field(default=1, ge=0, le=1)
    min_height: float = Field(default=.30, gt=0, le=1)

    @model_validator(mode="after")
    def valid_rectangle(self):
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("The zone must have positive width and height.")
        return self

    def bounds(self):
        return self.left, self.top, self.right, self.bottom


def setup():
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS camera_zones(video TEXT PRIMARY KEY, settings TEXT NOT NULL)")


@router.get("/videos/{video_id}/zone")
def read(video_id: UUID):
    if not (UPLOAD_DIR / f"{video_id.hex}.mp4").is_file():
        raise HTTPException(404, "Recording missing.")
    with closing(sqlite3.connect(DB_PATH)) as db:
        row = db.execute("SELECT settings FROM camera_zones WHERE video=?", (video_id.hex,)).fetchone()
    return CameraZone.model_validate_json(row[0]) if row else CameraZone()


@router.put("/videos/{video_id}/zone")
def save(video_id: UUID, zone: CameraZone):
    read(video_id)
    with closing(sqlite3.connect(DB_PATH)) as db, db:
        db.execute("INSERT OR REPLACE INTO camera_zones VALUES(?,?)", (video_id.hex, zone.model_dump_json()))
    return zone
