"""Compare visual activity in chosen passages of a local CFR cut, without audio."""
import argparse
import json
import math
from pathlib import Path
import subprocess

import numpy as np

from mv import probe
from review_common import video_rate
from screen_review import reader


def measure(video, ranges):
    path = Path(video).resolve()
    spec, fps = probe(path), video_rate(path)
    size = spec['width'], spec['height']
    frames = spec.get('nb_frames')
    if not str(frames).isdigit():
        frames = subprocess.check_output(['ffprobe','-v','error','-select_streams','V:0',
            '-count_frames','-show_entries','stream=nb_read_frames','-of','csv=p=0',str(path)],text=True)
    frames = int(frames)
    spans = []
    for name,start,stop in ranges:
        a,b = float(start),float(stop)
        if not (0 <= a < b <= frames/fps+1e-6):
            raise ValueError(f'{name} 需要片内起止秒，片长 {frames/fps:.4f} 秒')
        # Attribute a transition to the time at which its later frame appears.
        lo = max(1, math.ceil(a*fps-1e-7))
        hi = min(frames, math.ceil(b*fps-1e-7))
        if hi <= lo:
            raise ValueError(f'{name} 没有可比较的相邻帧')
        spans.append(dict(name=name,seconds=[a,b],frames=[lo,hi],samples=hi-lo))
    delta = np.zeros((frames,2))
    with reader(path,fps,size,frames,max_edge=320) as get:
        prev = get()
        for i in range(1,frames):
            image = get()
            d = np.abs(image-prev)
            delta[i] = d.mean(), (d>12).mean()
            prev = image
    for row in spans:
        lo,hi = row['frames']
        values = delta[lo:hi]
        row.update(medianDelta=round(float(np.median(values[:,0])),4),
                   p90Delta=round(float(np.percentile(values[:,0],90)),4),
                   medianChangedFraction=round(float(np.median(values[:,1])),5),
                   peakFrame=lo+int(np.argmax(values[:,0])) if values[:,0].max()>0 else None)
    return dict(fps=fps,frames=frames,graySize=list(prev.shape[::-1]),ranges=spans,
        interpretation='按后一帧计入区间，含切镜、光照、前景与机位。只定位动静变化，不评价表演或推断音乐。')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('video')
    parser.add_argument('--range',action='append',nargs=3,required=True,metavar=('NAME','START','STOP'))
    args=parser.parse_args()
    try:
        print(json.dumps(measure(args.video,args.range),ensure_ascii=False,indent=2))
    except (ValueError, KeyError, StopIteration, OSError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc) or '未读到视频流')
