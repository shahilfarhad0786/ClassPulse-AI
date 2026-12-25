"""Loopback-only RTSP/TCP test transmitter. RFC 2435 JPEG payloads."""
import socketserver
from threading import Event,Thread
from time import monotonic
from struct import pack
from urllib.parse import urlsplit
import cv2
from .sources import GeneratedVideo,LocalVideo
from pathlib import Path

FPS=5


def jpeg(frame):
    ok,data=cv2.imencode('.jpg',cv2.resize(frame,(640,360)),[cv2.IMWRITE_JPEG_QUALITY,80])
    if not ok:
        raise ValueError('JPEG encode failed')
    data=data.tobytes()
    pos=2
    tables={}
    while pos<len(data)-2:
        tag=data[pos+1]
        end=pos+2+int.from_bytes(data[pos+2:pos+4],'big')
        if end<=pos+4 or end>len(data):
            break
        if tag==219:
            for k in range(pos+4,end,65):
                tables[data[k]]=data[k+1:k+65]
        if tag==218:
            return tables[0]+tables[1],data[end:-2]
        pos=end
    raise ValueError('Invalid JPEG')


def packets(frame,seq,stamp):
    tables,scan=jpeg(frame)
    for offset in range(0,len(scan),1200):
        block=scan[offset:offset+1200]
        marker=128 if offset+len(block)==len(scan) else 0
        head=pack('!BBHII',128,26|marker,seq&65535,stamp&0xffffffff,1234)
        extra=b'' if offset else pack('!HH',0,len(tables))+tables
        body=head+pack('!IBBBB',offset,1,255,80,45)+extra+block
        yield b'$\x00'+pack('!H',len(body))+body
        seq+=1


class Stream(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(4)
        try:
            self.serve()
        except (OSError,ValueError,UnicodeError):
            return

    def serve(self):
        while True:
            line=self.rfile.readline(2048)
            if not line:
                return
            method,url,_=line.decode('ascii').split()
            headers={}
            for _ in range(32):
                line=self.rfile.readline(2048).decode('ascii').strip()
                if not line:
                    break
                k,v=line.split(':',1)
                headers[k.lower()]=v.strip()
            path=urlsplit(url).path.strip('/').split('/')[0]
            if path not in self.server.disabled:
                return
            pause=self.server.disabled[path]
            if pause.is_set():
                return
            reply='RTSP/1.0 200 OK\r\nCSeq: '+str(int(headers['cseq']))+'\r\n'
            body=''
            if method=='OPTIONS':
                reply+='Public: OPTIONS, DESCRIBE, SETUP, PLAY, TEARDOWN\r\n'
            elif method=='DESCRIBE':
                reply+='Content-Type: application/sdp\r\n'
                body=('v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=ClassPulse demo\r\n'
                      'c=IN IP4 127.0.0.1\r\nt=0 0\r\na=control:*\r\n'
                      'm=video 0 RTP/AVP 26\r\na=rtpmap:26 JPEG/90000\r\na=control:trackID=0\r\n')
            elif method=='SETUP':
                reply+='Transport: RTP/AVP/TCP;unicast;interleaved=0-1\r\nSession: 12345678;timeout=3600\r\n'
            elif method=='PLAY':
                reply+='Session: 12345678\r\n'
            else:
                return
            self.wfile.write((reply+f'Content-Length: {len(body)}\r\n\r\n'+body).encode())
            if method=='PLAY':
                break
        start=monotonic()
        seq=i=0
        while not self.server.stop.is_set():
            for item in self.server.source(path).frames():
                if pause.wait(max(0,start+i/FPS-monotonic())) or self.server.stop.is_set():
                    return
                for packet in packets(item.pixels,seq,i*(90000//FPS)):
                    self.wfile.write(packet)
                    seq+=1
                i+=1


class VirtualCCTV(socketserver.ThreadingTCPServer):
    daemon_threads=True
    def __init__(self,sample=False):
        self.sample=sample
        super().__init__(('127.0.0.1',0),Stream)
        self.stop=Event()
        self.disabled={name:Event() for name in ('room1','room2')}

    def source(self,name):
        if self.sample:
            return LocalVideo(Path(__file__).resolve().parents[1]/'sample.mp4')
        return GeneratedVideo(300,FPS,int(name=='room2'))

    def url(self,name):
        return f'rtsp://127.0.0.1:{self.server_address[1]}/{name}'

    def __enter__(self):
        self.thread=Thread(target=self.serve_forever,daemon=True)
        self.thread.start()
        return self

    def __exit__(self,*args):
        self.stop.set()
        self.shutdown()
        self.server_close()
        self.thread.join()
