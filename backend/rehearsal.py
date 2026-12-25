"""Virtual classroom rehearsal with real RTSP decoding and local teacher models."""
import os
from datetime import datetime,UTC,timedelta
from .timetable import ScheduledClass
from .live_models import Channel,ModelFleet
from .camera_input import CameraInput,open_rtsp
from functools import partial


def virtual_fleet(server,cpu=False):
    # Only the local JPEG test server uses these low-latency probe settings.
    os.environ['OPENCV_FFMPEG_CAPTURE_OPTIONS']='rtsp_transport;tcp|analyzeduration;300000|probesize;32768'
    now=datetime.now(UTC)
    slots=[]
    channels=[]
    for name in ('room1','room2'):
        label='Virtual '+name
        channels.append(Channel(label,CameraInput(partial(open_rtsp,server.url(name),authorized=True))))
        slots.append(ScheduledClass(label,'RTSP test','Generated scene',now,now+timedelta(hours=1)))
    fleet=ModelFleet(channels,slots)
    for worker in fleet.workers:
        worker.cpu=cpu
    return fleet
