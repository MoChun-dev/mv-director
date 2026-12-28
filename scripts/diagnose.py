"""Compare planned accents with observed frame differences in one exported clip."""
import argparse
import json
from pathlib import Path
import subprocess
import numpy as np
from review_common import timeline,video_rate


def changes(file, fps, crop):
    if abs(video_rate(file)-fps) > .001:
        raise ValueError('Use the same constant frame rate as the plan')
    vf = "scale=160:90:flags=area,format=gray"
    if crop:
        x,y,w,h = crop
        if x<0 or y<0 or w<=0 or h<=0:
            raise ValueError("invalid ROI")
        vf=f"crop={w}:{h}:{x}:{y},"+vf
    cmd=['ffmpeg','-v','error','-xerror','-i',str(file),'-map','0:V:0','-vf',vf,
         '-fps_mode','passthrough','-f','rawvideo','-pix_fmt','gray','-']
    values=[]
    prev=None
    with subprocess.Popen(cmd,stdout=subprocess.PIPE) as proc:
        while True:
            buf=proc.stdout.read(160*90)
            if not buf:
                break
            a=np.frombuffer(buf,np.uint8).astype(float)
            values.append(float(np.mean(abs(a-prev))/255) if prev is not None else 0)
            prev=a
        if proc.wait():
            raise ValueError("frame decoding failed")
    return np.array(values)


def diagnose(p, diff, radius):
    fps=p['fps']
    if len(diff)!=p['shots'][-1]['end']:
        raise ValueError("Use exactly the planned frame range")
    beats=np.array(p.get('beats',[]))*fps
    rows=[]
    for i,s in enumerate(p['shots'],1):
        for cue in s.get('accents',[]):
            at=s['frame']+cue['frame']
            cut=cue['via']=='cut'
            if not s['frame']<=at<s['end']:
                raise ValueError("accent outside shot")
            left=max(s['frame']+(0 if cut else 1),at-radius,1)
            right=min(s['end'],at+radius+1)
            nearest=min(len(diff)-1,int(np.floor(beats[np.argmin(abs(beats-at))]+.5))) if beats.size else None
            # An explicit target in clip frames takes precedence over a nearby beat.
            target=cue.get("targetFrame",nearest)
            if target is not None and (type(target)!=int or not 0<=target<len(diff)):
                raise ValueError("invalid targetFrame")
            peak=left+int(np.argmax(diff[left:right])) if right>left else None
            score=diff[peak] if peak is not None else 0
            if cue['via']=='hold' or at==0:
                reason='review-hold-or-entry'
            elif target is None:
                reason='mark-target'
            elif abs(target+cue.get("offsetFrames",0)-at)>1:
                reason='review-cut' if cut else 'review-keyframe'
            elif score<.012:
                reason='review-contrast-or-ROI'
            elif abs(peak-at)>1:
                reason='inspect-neighboring-cut' if cut else 'inspect-motion-peak'
            else:
                reason='review-staging'
            rows.append(dict(shot=i,frame=at,target=target,peak=peak,change=round(float(score),4),
                via=cue.get("via"), musicId=cue.get("musicId"), event=cue.get("event"),
                plannedOffset=at-target if target is not None else None,
                deltaFromPlan=peak-at if score>=.012 and peak is not None else None,
                deltaFrames=peak-target if score>=.012 and target is not None else None,
                next=reason,previewFrames=[max(0,at-radius),min(len(diff),at+radius+1)]))
    return dict(frames=len(diff),events=rows,coverage="marked" if rows else "mark-accents",
                strongestFrames=[int(i) for i in np.argsort(-diff)[:10] if diff[i]>=.012])


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('timeline',type=Path)
    ap.add_argument('video',type=Path)
    ap.add_argument('--crop',nargs=4,type=int,metavar=('X','Y','W','H'))
    ap.add_argument('--radius',type=int,default=5)
    a=ap.parse_args()
    if a.radius<1: ap.error("radius must be positive")
    p=timeline(a.timeline)
    if p.get('end') is not None and isinstance(json.loads(a.timeline.read_text(encoding='utf8'))['shots'][0],list):
        p['beats']=[t-p['start'] for t in p.get('beats',[]) if p['start']<=t<p['end']]
    print(json.dumps(diagnose(p,changes(a.video,p['fps'],a.crop),a.radius),ensure_ascii=False,indent=2))
