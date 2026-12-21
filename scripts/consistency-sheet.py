"""Arrange existing storyboard art or exact mid-shot video frames, optionally cropped."""
import argparse
from pathlib import Path
from review_common import check_rate, decoded, mosaic, timeline

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("plan", type=Path)
p.add_argument("out")
p.add_argument("--video", help="CFR export beginning at shot 1, matching project fps")
p.add_argument("--crops", action="store_true", help="Use per-shot reviewCrop [x,y,w,h]")
p.add_argument("--first", type=int, default=1, help="First shot, counting from 1")
p.add_argument("--count", type=int, default=100)
p.add_argument("--cols", type=int, default=3)
a = p.parse_args()
try:
    plan = timeline(a.plan)
    shots = plan["shots"]
    if not 1 <= a.first <= len(shots) or not 1 <= a.count <= 100:
        p.error("检查起始镜号与每页镜头数 (1–100)")
    selected = shots[a.first-1:a.first-1+a.count]
    frames, labels, crops, stills = [], [], [], []
    for n, s in enumerate(selected, a.first):
        f = s.get("reviewFrame", (s["frame"] + s["end"])//2)
        if type(f) is not int or not s["frame"] <= f < s["end"]:
            p.error(f"镜头 {n} 的 reviewFrame 应为该镜内的视频绝对帧号")
        frames.append(f)
        labels.append(f"#{n:02}   {s['at']:.3f}s" + (f"   F{f}" if a.video else ""))
        crops.append(s.get("reviewCrop") if a.crops else None)
        if not a.video:
            file = s.get("proof") or s.get("image")
            if not file:
                p.error(f"镜头 {n} 缺 proof 或 image，请提供原画或使用 --video")
            stills.append(a.plan.parent / file)
    if a.video:
        check_rate(a.video, plan["fps"])
        with decoded(a.video, frames) as files:
            mosaic(list(zip(files, crops, labels)), a.out, a.cols)
    else:
        mosaic(list(zip(stills, crops, labels)), a.out, a.cols)
    print(f"镜头 {a.first}–{a.first+len(selected)-1} / {len(shots)}")
except (ValueError, OSError) as e:
    p.error(str(e))
