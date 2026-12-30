"""Cross-check the recorded lens against the camera sampled by the renderer."""
import json
import math
from pathlib import Path
import subprocess

from direction import finite, require


def review(plan, trace, bound, final, result, note):
    if not any("cameraMove" in s for s in plan["shots"]):
        return
    require(all(type(plan.get(k)) is int and plan[k]>0 for k in ("width","height")),
            "cameraMove 需画幅宽高")
    for shot in plan["shots"]:
        if "cameraMove" in shot:
            require(isinstance(shot["cameraMove"],dict),"cameraMove 需对象")
    run=subprocess.run(["node",Path(__file__).with_name("camera-path.cjs")],
        input=json.dumps(plan),capture_output=True,text=True)
    require(not run.returncode,run.stderr[:500])
    expected=json.loads(run.stdout)
    result["camera"]=[]
    for n,(s,path) in enumerate(zip(plan["shots"],expected),1):
        if path is None:
            continue
        require("travel" not in s and not any(x in ("push","hit") for x in s.get("fx",[])),
                "cameraMove 不与 travel、push、hit 叠加")
        data=trace.get("shots",{}).get(str(n),{}).get("cameraPath")
        measured=bound and isinstance(data,list) and len(data)==len(path) and all(
            isinstance(a,list) and len(a)==3 and all(map(finite,a)) and
            max(abs(x-y) for x,y in zip(a,b))<.0001 for a,b in zip(data,path))
        if final and not measured:
            result["issues"].append(dict(code="cameraMismatch",shots=[n],
                detail="缺本版逐帧实测 cameraPath，或机位与设计不符"))
        rows=data if measured else path
        radius=math.hypot(plan["width"],plan["height"])/2
        speeds=[math.dist(a[:2],b[:2])+radius*abs(a[2]-b[2]) for a,b in zip(rows,rows[1:])]
        peak=max(speeds,default=0)
        stop=next((i+1 for i in reversed(range(len(speeds))) if speeds[i]>.1),0)
        if peak<.1:
            note("cameraHold",[n],"整镜路径几乎停住，核对是否有意留白")
        if peak>.06*radius:
            note("cameraSpeed",[n],"机位移速较快，检查主体、字幕和前景遮挡")
        result["camera"].append(dict(shot=n,verified=measured,
            peakFrame=s["frame"]+speeds.index(peak) if speeds else None,
            peakEdgePx=round(peak,2),settledFrames=len(rows)-1-stop,
            start=rows[0],end=rows[-1],reveal=s["cameraMove"]["reveal"]))
