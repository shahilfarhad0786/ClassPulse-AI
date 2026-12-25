"""Fit legacy 4:3 and other sources without changing candidate proportions."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Layout:
    width: int
    height: int

    def __post_init__(self):
        if min(self.width,self.height) <= 0:
            raise ValueError("Invalid frame dimensions")

    def fit(self):
        scale = min(960/self.width,540/self.height)
        w,h = max(1,round(self.width*scale)),max(1,round(self.height*scale))
        return (960-w)//2,(540-h)//2,w,h

    def prepare(self, image):
        import cv2
        import numpy as np
        if image.shape[:2] != (self.height,self.width):
            raise ValueError("Frame size changed. Split this recording at the change.")
        if image.ndim==2:
            image=cv2.cvtColor(image,cv2.COLOR_GRAY2BGR)
        elif image.shape[2]==4:
            image=cv2.cvtColor(image,cv2.COLOR_BGRA2BGR)
        x,y,w,h=self.fit()
        method=cv2.INTER_AREA if self.width>=w else cv2.INTER_LINEAR
        resized=cv2.resize(image,(w,h),interpolation=method)
        if (w,h)==(960,540):
            return resized
        canvas=np.full((540,960,3),114,dtype=np.uint8)
        canvas[y:y+h,x:x+w]=resized
        return canvas

    def project(self, box):
        a,b,c,d=box
        x,y,w,h=self.fit()
        return [(x+a*w)/960,(y+b*h)/540,(x+c*w)/960,(y+d*h)/540]

    def original(self, box):
        if not box:
            return []
        a,b,c,d=box
        x,y,w,h=self.fit()
        values=((a*960-x)/w,(b*540-y)/h,(c*960-x)/w,(d*540-y)/h)
        return [round(max(0,min(1,v)),6) for v in values]
