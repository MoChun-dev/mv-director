"""Advisory single-pose exposure for a wide, single-actor PNG. Never grades acting."""
import json
from collections import defaultdict
from statistics import median

from direction import finite, text


def base_rect(path, crop):
    """Opaque extent of the unanimated drawing, in the cropped rig's coordinates."""
    from PIL import Image
    with Image.open(path) as image:
        if crop:
            x, y, width, height = crop
            image = image.crop((x, y, x + width, y + height))
        alpha = image.convert("RGBA").getchannel("A")
        if alpha.getextrema()[0] > 32:
            return None  # An opaque plate gives no body extent.
        return alpha.point([0]*33 + [255]*223).getbbox()


def enclosed(rect, transform, width, height):
    if not (isinstance(transform,list) and len(transform)==6 and all(map(finite,transform))):
        return False
    a,b,c,d,e,f = transform
    return abs(a*d-b*c)>1e-9 and all(
        0 <= a*x+c*y+e <= width and 0 <= b*x+d*y+f <= height
        for x in rect[::2] for y in rect[1::2])


def exposures(plan, base, trace, performance, wide):
    """Compare like evidence only. A zoom or a change of name cannot reset a measured pose."""
    fps = plan["fps"]
    observed = {r["shot"] for r in performance["png"]} - set(performance["unresolved"])
    spans, cache = [], {}
    previous = None
    for n, shot in enumerate(plan["shots"],1):
        ids = shot.get("characterIds")
        if (not wide(shot) or not isinstance(ids,list) or len(ids)!=1
                or shot.get("subjectType") in ("object","environment","graphic","text")
                or shot.get("motionDriver") in ("model","layers")
                or shot.get("performance",{}).get("mode") in ("snap","cel")
                or shot.get("layers")):
            continue
        if not shot.get("pngRig") and n not in performance["held"]:
            continue
        actor = ids[0]
        pose = shot.get("poseId")
        key = ("plan",pose if text(pose) else n)
        first, end = shot["frame"],shot["end"]
        intervals = [(first,end)]
        basis = "plan"
        parts = []
        if trace is not None and shot.get("pngRig"):
            if n not in observed:
                continue
            data = trace["shots"][str(n)]
            rig = data["pngRig"]
            parts = sorted({p["kind"] for p in rig["bindings"].values()})
            if not set(parts) <= {"hem","strand","eye"}:
                continue
            path = base/shot["pngRig"]
            cfg = json.loads(path.read_text(encoding="utf8"))
            crop = tuple(cfg.get("crop") or ())
            key = ("png",rig["imageSha256"],crop)
            projection = (data.get("pngFace") or {}).get("projection") or []
            visible = data.get("pngVisible")
            if (not cfg.get("key") and visible is not None and len(projection)==end-first
                    and plan.get("width") and plan.get("height")):
                if key not in cache:
                    cache[key] = base_rect(path.parent/cfg["image"],crop)
                rect = cache[key]
                if rect:
                    basis = "projectedBase"
                    intervals = []
                    for j,matrix in enumerate(projection):
                        if not visible[j] or not enclosed(rect,matrix,plan["width"],plan["height"]):
                            continue
                        frame=first+j
                        if intervals and intervals[-1][1]==frame:
                            intervals[-1]=(intervals[-1][0],frame+1)
                        else:
                            intervals.append((frame,frame+1))
        for start, stop in intervals:
            identity=(actor,basis,key)
            if previous==identity and spans[-1]["end"]==start:
                row=spans[-1]
                row["end"]=stop
                row["shots"].append(n)
                row["bindings"]=sorted(set(row["bindings"]+parts))
            else:
                spans.append(dict(actor=actor,shots=[n],first=start,end=stop,basis=basis,bindings=parts))
            previous=identity
    groups=defaultdict(list)
    for row in spans:
        row["frames"]=row["end"]-row["first"]
        row["seconds"]=round(row["frames"]/fps,3)
        groups[row["actor"],row["basis"]].append(row)
    # One suggested comparison per group, never a duration ceiling or a blocking note.
    for rows in groups.values():
        if len(rows)<3:
            continue
        longest=max(rows,key=lambda r:r["frames"])
        others=[r["frames"] for r in rows if r is not longest]
        if (longest["frames"]>max(others) and longest["frames"]>=2*median(others)
                and longest["frames"]>=fps/2):
            longest.update(compare=True,peerMedianFrames=median(others))
    return spans


def style_spans(plan):
    """Describe declared departures and returns. No style classification from pixels."""
    base=plan.get("style")
    if not text(base):
        return []
    out=[]
    for i,shot in enumerate(plan["shots"],1):
        style=shot.get("style") or base
        if style==base:
            if out and out[-1]["returnShot"] is None:
                out[-1]["returnShot"]=i
            continue
        if not out or out[-1]["returnShot"] is not None:
            out.append(dict(first=shot["frame"],shots=[],returnShot=None))
        out[-1]["shots"].append(i)
        out[-1]["end"]=shot["end"]
    return out
