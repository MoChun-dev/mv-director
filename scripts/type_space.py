"""Suggest nearby quiet areas for a visible line, using the actual clean cut."""
import math
import re
import numpy as np


def brightness(plan,cue):
    cfg=plan.get('typography',{})
    style={**cfg}
    if cfg.get('cues'):
        style.update(cfg['cues'][cue-1])
    palette=plan.get('colors') or []
    color=style.get('color',palette[1] if len(palette)>1 else '#ffffff')
    if not isinstance(color,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',color):
        return None
    return sum(int(color[i:i+2],16)*weight for i,weight in zip((1,3,5),(.213,.715,.072)))


class SpaceCheck:
    """A placement hint, never a readability grade. Reject overlays and mixed cues."""
    steps=[(dx,dy) for dx in (0,-.06,.06,-.12,.12) for dy in (0,-.08,.08,-.16,.16)]

    def __init__(self,plan,lines):
        self.plan=plan
        self.rows={l["cue"]:[] for l in lines}
        self.ink={l["cue"]:brightness(plan,l["cue"]) for l in lines}
        self.cues=np.zeros(plan["shots"][-1]["end"],dtype=int)
        for line in lines:
            part=self.cues[line["first"]:line["end"]]
            part[:]=np.where(part==0,line["cue"],-1)

    def observe(self,f,bg,mask,keep):
        i=int(self.cues[f])
        if i<1 or self.ink[i] is None:
            return
        height,width=mask.shape
        y,x=np.nonzero(mask)
        if len(x)<max(10,width*height*.0003):
            return
        # Exclude isolated encoder noise. A rectangular envelope is conservative
        # for irregular stacks and cannot recover a hidden glyph.
        x0,x1=np.quantile(x,[.01,.99]).astype(int)
        y0,y1=np.quantile(y,[.01,.99]).astype(int)
        if x1-x0>.94*width or y1-y0>.94*height:
            return
        keep=([round(v*s) for v,s in zip(keep,[width/self.plan["width"],height/self.plan["height"]]*2)]
              if keep else None)
        scores=[]
        for dx,dy in self.steps:
            l=x0+round(dx*width)
            t=y0+round(dy*height)
            r=l+x1-x0+1
            b=t+y1-y0+1
            if (dx or dy) and (l<.035*width or t<.035*height or r>.965*width or b>.965*height or
                  keep and l<keep[0]+keep[2] and r>keep[0] and t<keep[1]+keep[3] and b>keep[1]):
                scores.append(math.inf)
                continue
            tile=bg[t:b,l:r].astype(np.float32)
            close=1-np.abs(tile-self.ink[i])/255
            texture=(np.count_nonzero(abs(np.diff(tile,axis=0))>18)+
                     np.count_nonzero(abs(np.diff(tile,axis=1))>18))/(2*tile.size)
            scores.append(float(np.mean(close**2)+texture*.5))
        self.rows[i].append((f,len(x),scores))

    def result(self,i,lo,hi):
        # Evaluate all settled poses, including cuts inside the cue. Keep a
        # representative of the worst time, not merely the preferred frame.
        rows=[r for r in self.rows[i] if lo<=r[0]<hi]
        if not rows:
            return {}
        threshold=.5*max(r[1] for r in rows)
        rows=[r for r in rows if r[1]>=threshold]
        data=np.asarray([r[2] for r in rows])
        bad=int(data[:,0].argmax())
        res=dict(frames=len(rows),riskFrame=rows[bad][0],shift=None)
        valid=np.isfinite(data).all(axis=0)
        values=data[:,valid]
        steps=[s for k,s in enumerate(self.steps) if valid[k]]
        cost=(values.mean(axis=0)+np.quantile(values,.9,axis=0))*.5
        j=int(np.argmin(cost+np.array([.22*math.hypot(*s) for s in steps])))
        if j and cost[0]-cost[j]>.075:
            res["shift"]=list(steps[j])
        return res

