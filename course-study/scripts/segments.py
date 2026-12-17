"""Pause-based cuts with a fixed-interval fallback. Never remove audio, including breaks."""
from array import array
import math
import subprocess
import sys


def levels(path,track):
    # Decode once to a mono, low-rate analysis stream. No video or ASR.
    args=['ffmpeg','-nostdin','-v','error','-i',str(path),'-map',f'0:a:{track}',
          '-vn','-ac','1','-ar','8000','-f','s16le','-']
    result=[]
    with subprocess.Popen(args,stdout=subprocess.PIPE) as proc:
        while raw:=proc.stdout.read(320*1000):
            samples=array('h',raw)
            if sys.byteorder=='big': samples.byteswap()
            for n in range(0,len(samples),160):
                frame=samples[n:n+160]
                value=math.sqrt(sum(x*x for x in frame)/len(frame))
                result.append(20*math.log10(max(1,value)/32768))
    if proc.returncode: raise ValueError('无法分析音轨停顿')
    return result


def adjust(db,center,radius):
    a=max(0,(center-radius)//20)
    b=min(len(db),(center+radius)//20)
    if b<=a: return center
    window=db[a:b]
    threshold=min(-35,max(-65,sorted(window)[int(len(window)*.8)]-12))
    start=0
    candidates=[]
    for j,x in enumerate(window+[0]):
        if x<=threshold: continue
        left,right=(a+start)*20,(a+j)*20
        length=right-left
        if length>=400:
            edge=min(600,length//2)
            t=max(left+edge,min(center,right-edge))
            candidates.append((min(length,1200)-abs(center-t)/20,-abs(center-t),t))
        start=j+1
    return max(candidates)[-1] if candidates else center


def windows(total,step,pad,db=None):
    cuts=[0]
    for center in range(step,total,step):
        radius=min(15000,step//4)
        t=adjust(db,center,radius) if db is not None else center
        if db is not None and total-t < min(10000,step//5):
            continue
        if not cuts[-1]<t<total: raise ValueError('停顿切点越界')
        cuts.append(t)
    cuts.append(total)
    return [dict(id=f'w{a:010}',start=max(0,a-pad),end=min(total,b+pad),core=[a,b])
            for a,b in zip(cuts,cuts[1:])]
