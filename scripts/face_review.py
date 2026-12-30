"""Check the registered eyes and lips in decoded video. Geometry comes from the actual draw call."""
from pathlib import Path
import json

import numpy as np
from PIL import Image

from direction import require
from blink_proof import BlinkProof, in_view


def _grid(rect):
    x,y,w,h=rect
    require(all(type(i) is int and i>=0 for i in rect) and w>0 and h>0,"检查人物裁片上的局部区域")
    # Sample the same actor-local points through a pan, zoom or roll. Avoid
    # unbounded allocations on high resolution originals.
    return np.meshgrid(np.linspace(x+.5,x+w-.5,min(96,w)),np.linspace(y+.5,y+h-.5,min(72,h)))


def _project(grid,matrix,size):
    xx,yy=grid
    a,b,c,d,e,f=matrix
    x=a*xx+c*yy+e-.5
    y=b*xx+d*yy+f-.5
    ok=(x>=0)&(x<size[0]-1)&(y>=0)&(y<size[1]-1)
    return x,y,ok


def _changes(points,matrix,changed,connected_count):
    """Count distinct decoded pixels inside the projected polygon, even for tiny eyes.

    A box around a tilted eye can include a moving fringe. Repeated nearest-
    neighbour samples of one bright codec speck must not look like an iris.
    """
    a,b,c,d,e,f=matrix
    projected=points @ np.array([[a,b],[c,d]]) + (e,f)
    h,w=changed.shape
    x,y=np.floor(np.clip(projected.min(0),0,(w,h))).astype(int)
    r,s=np.ceil(np.clip(projected.max(0),0,(w,h))).astype(int)
    patch=changed[y:s,x:r]
    if not patch.any():
        return 0
    v,u=np.nonzero(patch)
    xx,yy=u+x+.5,v+y+.5
    inside=np.zeros(len(xx),dtype=bool)
    x0,y0=projected[-1]
    for x1,y1 in projected:
        if y0!=y1:
            inside ^= ((y0>yy)!=(y1>yy)) & (xx<x0+(yy-y0)*(x1-x0)/(y1-y0))
        x0,y0=x1,y1
    valid=np.zeros_like(patch)
    valid[v[inside],u[inside]]=True
    return connected_count(valid)


def _texture(frame,x,y,mask=None):
    # Luma correlation cancels global brightness and contrast changes. It
    # cannot distinguish a foreground wipe from a second animation pass.
    u,v=x.astype(int),y.astype(int)
    fx,fy=x-u,y-v
    def gray(dx,dy):
        rgb=frame[v+dy,u+dx]
        return rgb[:,:,0]*.30+rgb[:,:,1]*.59+rgb[:,:,2]*.11
    sample=(1-fy)*((1-fx)*gray(0,0)+fx*gray(1,0))+fy*((1-fx)*gray(0,1)+fx*gray(1,1))
    if mask is not None:
        sample=sample[mask]
        if sample.size<4:
            return None
    centered=sample-sample.mean()
    return centered/np.linalg.norm(centered) if sample.std()>5 else None


def _motion_envelope(cfg):
    """Conservative source rectangles. Include the entire reachable arc of each detached edge."""
    out=[]
    for eye in cfg.get("eyes",[]):
        x,y,w,h=eye["box"]
        out.append((x,y,x+w,y+h))
    for lock in cfg.get("strands",[])+cfg.get("hems",[]):
        pts=np.asarray(lock["matte"],float)
        radius=np.linalg.norm(pts-np.asarray(lock["root"]),axis=1).max()
        pad=2+2*radius*np.sin(np.deg2rad(abs(lock["angle"]))/2)
        out.append((*(pts.min(axis=0)-pad),*(pts.max(axis=0)+pad)))
    return out


def _outside(changed,matrix,envelope,connected_count):
    """Held and live exports retain the same camera, captions, effects and independent parts."""
    yy,xx=np.nonzero(changed)
    if not len(xx):
        return 0
    a,b,c,d,e,f=matrix
    x,y=xx+.5-e,yy+.5-f
    det=a*d-b*c
    u,v=(d*x-c*y)/det,(a*y-b*x)/det
    # Allow for edge sampling and colour subsampling in the delivery encode.
    pad=5*max(np.hypot(a,b),np.hypot(c,d))/abs(det)
    outside=np.ones(len(xx),bool)
    for l,t,r,s in envelope:
        outside &= (u<l-pad)|(u>r+pad)|(v<t-pad)|(v>s+pad)
    if not outside.any():
        return 0
    mask=np.zeros_like(changed)
    mask[yy[outside],xx[outside]]=True
    return connected_count(mask)


class FaceReview:
    def __init__(self, base, shot, data, size):
        self.size=size
        cfg=json.loads((Path(base)/shot["pngRig"]).read_text(encoding="utf8"))
        self.matrix=data["pngFace"]["projection"]
        self.envelope=_motion_envelope(cfg)
        self.outside=[]
        self.outside_peak=0
        self.mouth=_grid(cfg["mouthBox"]) if "mouthBox" in cfg else None
        if self.mouth is not None:
            x,y,w,h=cfg["mouthBox"]
            self.lips=np.array([[x,y],[x+w,y],[x+w,y+h],[x,y+h]])
            self.area=w*h
        self.gazes={}
        self.channels=data.get("pngGaze",{})
        self.peaks={}
        self.guards={k:_grid(r) for k,r in cfg.get("protect",{}).items()}
        self.guard_ref={}
        self.stability={k:dict(frames=0,reviewFrames=[]) for k in self.guards}
        self.lids={}
        self.lid_peaks={}
        self.half_peaks={}
        self.strands={s["id"]:np.asarray(s["matte"],float) for s in cfg.get("strands",[])}
        self.strand_peaks={k:dict(peakPixels=0,frame=None,changedFrames=0) for k in self.strands}
        for eye in cfg.get("eyes",[]):
            name=eye["id"]
            lid=data.get("pngLids",{}).get(name)
            if eye.get("param") and lid:
                x,y,w,h=eye["box"]
                self.lids[name]=(np.array([[x,y],[x+w,y],[x+w,y+h],[x,y+h]]),lid)
                if min(lid)<=.1:
                    self.lid_peaks[name]=dict(peakPixels=0,frame=None)
                if min(lid)<=.1 and cfg.get("half"):
                    self.half_peaks[name]=dict(peakPixels=0,frame=None)
            if not eye.get("gaze"):
                continue
            pts=np.asarray(eye["gaze"].get("aperture"),dtype=float)
            require(pts.ndim==2 and pts.shape[0]>=3 and pts.shape[1]==2 and np.isfinite(pts).all(),
                    "缺有效的眼裂轮廓 "+name)
            self.gazes[name]=pts
            self.peaks[name]=dict(peakPixels=0,frame=None)
        self.blinks=BlinkProof(self.lids, bool(cfg.get("half")))
        self.reference=None
        self.masks={}
        # The first frame may show a passing obstruction. Use the original
        # drawing for registration instead of learning the train / curtain as a face.
        if self.mouth is not None or self.guards:
            with Image.open((Path(base)/shot["pngRig"]).parent/cfg["image"]) as image:
                original=np.asarray(image.convert("RGBA"))
            ox,oy=cfg.get("crop",[0,0])[:2]
            def original_texture(grid,key):
                x,y,inside=_project(grid,(1,0,0,1,ox,oy),(original.shape[1],original.shape[0]))
                if not inside.all():
                    return None
                # A clear notch near hair shows the moving background. It
                # contains no source ink to track against the actor's face.
                u,v=x.astype(int),y.astype(int)
                solid=original[:,:,3]>224
                valid=solid[v,u]&solid[v,u+1]&solid[v+1,u]&solid[v+1,u+1]
                if np.count_nonzero(valid)>=4:
                    self.masks[key]=valid
                return _texture(original,x,y,self.masks.get(key))
            for key,grid in self.guards.items():
                source=original_texture(grid,key)
                if source is not None:
                    self.guard_ref[key]=source
            if self.mouth is not None:
                self.reference=original_texture(self.mouth,None)
        self.visible=0
        self.leaks=[]
        self.drift=[]

    def observe(self,t,f,frame,changed,connected_count):
        matrix=self.matrix[t]
        if matrix is None:
            return
        outside=_outside(changed,matrix,self.envelope,connected_count)
        self.outside_peak=max(self.outside_peak,outside)
        if outside>=max(12,changed.size*.0001):
            self.outside.append(f)
        # A screen-space glitch may affect the animated and held renders
        # equally. Also compare the same landmark through the moving camera.
        for key,grid in self.guards.items():
            x,y,ok=_project(grid,matrix,self.size)
            if not ok.all():
                continue
            texture=_texture(frame,x,y,self.masks.get(key))
            if texture is None:
                continue
            ref=self.guard_ref.setdefault(key,texture)
            self.stability[key]["frames"]+=1
            if (texture*ref).sum()<.84:
                self.stability[key]["reviewFrames"].append(f)
        # A visible lid must not stand in for wind on an off-screen strand.
        # Test inside the original free mattes, excluding face and scenery.
        for name,points in self.strands.items():
            row=self.strand_peaks[name]
            count=_changes(points,matrix,changed,connected_count)
            if count:
                row["changedFrames"]+=1
                if count>row["peakPixels"]:
                    row.update(peakPixels=count,frame=f)
        for key,(points,values) in self.lids.items():
            count=_changes(points,matrix,changed,connected_count)
            if in_view(points,matrix,self.size):
                a,b,c,d=matrix[:4]
                area=(points[2]-points[0]).prod()*abs(a*d-b*c)
                moved=key in self.channels and self.channels[key][t][2]>=2
                self.blinks.observe(key,f,values[t],count,area,moved)
            if key in self.half_peaks and values[t]==.5:
                if count>self.half_peaks[key]["peakPixels"]:
                    self.half_peaks[key].update(peakPixels=count,frame=f)
            if values[t]>.1:
                continue
            if count>self.lid_peaks[key]["peakPixels"]:
                self.lid_peaks[key].update(peakPixels=count,frame=f)
        for key,points in self.gazes.items():
            if self.channels[key][t][2]<2:
                continue  # blink or total occlusion cannot witness an iris turn
            count=_changes(points,matrix,changed,connected_count)
            if count>self.peaks[key]["peakPixels"]:
                self.peaks[key].update(peakPixels=count,frame=f)
        if self.mouth is None:
            return
        count=_changes(self.lips,matrix,changed,connected_count)
        x,y,ok=_project(self.mouth,matrix,self.size)
        a,b,c,d=matrix[:4]
        if count>=max(4,self.area*abs(a*d-b*c)*.01):
            self.leaks.append(f)
        if not ok.all():
            return
        current=_texture(frame,x,y,self.masks.get(None))
        if current is None:
            return
        self.visible+=1
        if self.reference is None:
            self.reference=current
        elif (current*self.reference).sum()<.84:
            self.drift.append(f)

    def finish(self,n,note):
        failures=[]
        if self.outside:
            if len(self.outside)>1 or self.outside_peak>=max(32,np.prod(self.size)*.0004):
                failures.append("outsideBindings")
            note("outsideBindings",[n],f"第 {self.outside[0]} 帧起，冻结对照在已绑定部位之外仍有成片差异。核对额外变形、投影与两版合成的一致性")
        for name,row in self.stability.items():
            if not row["frames"]:
                note("protectOutside",[n],name+" 没有可跟踪的完整纹理，检查取框和裁切")
            elif row["reviewFrames"]:
                note("protectDrift",[n],name+f" 抵消运镜后从 F{row['reviewFrames'][0]} 起变化。复看遮挡、切片和肩颈牵连")
        if self.strand_peaks and not any(row["peakPixels"] for row in self.strand_peaks.values()):
            failures.append("noScreenHair")
            note("noScreenHair",[n],"发束遮罩内没有可见差异。查实际裁切、遮挡和自由端，不用眼睑动作替代")
        for name,row in self.half_peaks.items():
            if not row["peakPixels"]:
                failures.append("noScreenHalf")
                note("noScreenHalf",[n],name+" 半闭帧未测到可见差异，复看实际曝光")
        for name,row in self.lid_peaks.items():
            if not row["peakPixels"]:
                failures.append("noScreenLid")
                note("noScreenLid",[n],name+" 合眼时成片无可辨局部差异，复看遮挡、取景与闭眼稿")
        for key,row in self.peaks.items():
            if not row["peakPixels"]:
                failures.append("noScreenGaze")
                note("noScreenGaze",[n],key+" 在成片眼区与冻结版无可辨变化。查裁切、遮挡和移眸幅度")
        if self.leaks:
            failures.append("mouthLeak")
            note("mouthLeak",[n],f"第 {self.leaks[0]} 帧起嘴部与冻结版出现局部差异。移除重叠动作，复查压缩和投影")
        if self.drift:
            note("mouthDrift",[n],f"抵消机位后，唇区从第 {self.drift[0]} 帧起有明显变化。复看遮挡、故障切片或后加的局部变形")
        if self.mouth is not None and not self.visible:
            note("mouthOutside",[n],"没有完整可见的唇区供复看。检查裁片与投影")
        return dict(blinkEvents=self.blinks.events(),gaze=self.peaks,lids=self.lid_peaks,half=self.half_peaks,strands=self.strand_peaks,protected=self.stability,
                    outsideFrames=self.outside,outsidePeak=self.outside_peak,
                    mouthFrames=self.visible,leakFrames=self.leaks,
                    reviewFrames=self.drift,blocking=failures)
