"""Prove each opening, closure and reopening on the decoded, registered face.

An animated track by itself cannot prove that a lid was on screen. A single
peak in a shot cannot prove a second event. Work per eye and per event.
"""
import math
import numpy as np

from direction import require, finite
from eye_rhythm import runs, observed


def in_view(points,matrix,size):
    a,b,c,d,e,f=matrix
    p=points @ np.array([[a,b],[c,d]]) + (e,f)
    x,y=p.mean(axis=0)
    return 0<=x<size[0] and 0<=y<size[1]


class BlinkProof:
    def __init__(self, names, half=False):
        self.samples={name:{} for name in names}
        self.half=half

    def observe(self, key, frame, openness, count, area, shifted=False):
        # Small paired clusters within the projected eye, not a single codec
        # spark. Reopening at rest should return to the frozen eye.
        signal=count>=max(4,area*.006)
        state=("shut" if openness<=.1 else "half") if openness<.9 else "open"
        credible=(shifted or count<=max(4,area*.012)) if state=="open" else signal
        self.samples[key][frame]=(state,bool(credible))

    def events(self):
        if not self.samples:
            return []
        common=set.intersection(*(set(row) for row in self.samples.values()))
        if not common:
            return []
        def all_at(f,state):
            return f in common and all(row[f]==(state,True) for row in self.samples.values())
        lo,hi=min(common),max(common)
        spans=runs(f in common and any(row[f][0]!="open" for row in self.samples.values())
                   for f in range(lo,hi+1))
        evidence=[]
        for start,stop in spans:
            a,b=start+lo,stop+lo
            if not (all_at(a-1,"open") and all_at(b+1,"open")):
                continue
            closed=[t for t in range(a,b+1) if all_at(t,"shut")]
            if not closed or len(closed)!=closed[-1]-closed[0]+1:
                continue
            if any(any(row[t][0]=="shut" for row in self.samples.values()) and not all_at(t,"shut")
                   for t in range(a,b+1)):
                continue
            # A three-cel exposure must reach the intermediate drawing both ways.
            if self.half and not (any(all_at(t,"half") for t in range(a,closed[0]))
                                  and any(all_at(t,"half") for t in range(closed[-1]+1,b+1))):
                continue
            evidence.append(dict(frame=(closed[0]+closed[-1])//2, before=a-1,
                                 closed=closed, after=b+1, eyes=list(self.samples), half=self.half))
        return evidence


def perceptible(event,fps):
    # A single sub-60ms flash can be mistaken for a bad cut. Retain the
    # drawing for two frames at 24/30 fps and scale to the delivery rate.
    return math.ceil(.06*fps)<=len(event["closed"])<=.6*fps

class ScreenLids:
    """Other rigs supply shot-local curves and final-space boxes from the draw call.

    Their reference export holds the lids open and retains the same gaze,
    camera and all other layers. It cannot substitute for a bound PNG rig.
    """
    def __init__(self, data, shot, plan):
        tracks=data.get("eyeLids")
        length=shot["end"]-shot["frame"]
        require(not shot.get("pngRig") and isinstance(tracks,dict) and 1<=len(tracks)<=2
                and set(tracks)<=set(shot.get("motionParts",[])),"eyeLids 按实际眼睑部件 id 登记")
        for rows in tracks.values():
            require(isinstance(rows,list) and len(rows)==length and all(isinstance(r,list) and len(r)==5
                and finite(r[0]) and 0<=r[0]<=1 and all(type(x) is int for x in r[1:])
                and min(r[1:3])>=0 and min(r[3:])>=2 and r[1]+r[3]<=plan["width"] and r[2]+r[4]<=plan["height"]
                for r in rows),"eyeLids 每帧用 [开度,x,y,w,h]，区域为成片内的眼框")
        self.rows=tracks
        self.proof=BlinkProof(tracks)
        cfg=dict(eyes=[dict(id=k,param=k) for k in tracks])
        values={k:[r[0] for r in rows] for k,rows in tracks.items()}
        self.measured=observed(cfg,dict(pngLids=values),length,shot["frame"],plan["fps"])

    def observe(self,t,f,frame,changed,connected_count):
        for key,rows in self.rows.items():
            level,x,y,w,h=rows[t]
            count=connected_count(changed[y:y+h,x:x+w])
            self.proof.observe(key,f,level,count,w*h)

    def finish(self,n,note):
        return dict(blinkEvents=self.proof.events(),blocking=[],source="eyeLids",lidTrack=self.measured)
