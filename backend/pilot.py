import asyncio,sys,json,io
from pathlib import Path
from PIL import Image
from typing import Literal
from fastapi import Query
from fastapi import APIRouter,HTTPException,Request
from fastapi.responses import JSONResponse

router=APIRouter()
worker=None
busy=asyncio.Lock()

async def shutdown():
    global worker
    old,worker=worker,None
    if old:
        if old.returncode is None:
            try:old.kill()
            except ProcessLookupError:pass
        await old.communicate()

async def predict(data, mode="teacher", threshold=25):
    global worker
    if worker is None or worker.returncode is not None:
        worker=await asyncio.create_subprocess_exec(sys.executable,'-I','-B','-u',str(Path(__file__).with_name('pilot_worker.py')),
            stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE)
    marker={'people':b'P','teacher':b'T','exam':b'E'}[mode]
    worker.stdin.write(len(data).to_bytes(4,'big')+marker+bytes([threshold])+data)
    await worker.stdin.drain()
    return json.loads(await worker.stdout.readline())

@router.post('/pilot/detect')
async def detect(request:Request, mode:Literal["people","teacher","exam"]="teacher", threshold:int=Query(25,ge=5,le=95)):
    if request.state.role!='admin' or request.headers.get('x-classpulse')!='preview':
        raise HTTPException(403,'Admin preview only.')
    if request.headers.get('content-type')!='image/jpeg':raise HTTPException(415,'JPEG only.')
    data=bytearray()
    async for part in request.stream():
        if len(data)+len(part)>1500000:raise HTTPException(413,'Frame too large.')
        data.extend(part)
    try:
        with Image.open(io.BytesIO(data),formats=['JPEG']) as im:
            if im.size!=(960,540):raise ValueError()
            im.verify()
    except Exception:raise HTTPException(422,'Invalid preview frame.')
    if busy.locked():raise HTTPException(429,'Another frame is processing.')
    async with busy:
        try:
            result=await asyncio.wait_for(predict(data,mode,threshold),60)
            return JSONResponse(result,headers={'Cache-Control':'no-store'})
        except asyncio.CancelledError:
            await shutdown()
            raise
        except Exception:
            await shutdown()
            raise HTTPException(503,'Live detector unavailable. Check the server.')

