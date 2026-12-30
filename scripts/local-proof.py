"""Test one effect at a time: registered OFF vs ON, from any renderer."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from screen_review import reader
from mv import probe

from direction import check_roi, finite, require, digest
from review_common import video_rate, decoded, mosaic, timeline


def test(cfg, reference, take, sheet=None, offset=0):
    require(isinstance(cfg,dict), "检查配置应为对象")
    window = cfg.get("window")
    require(isinstance(window,list) and len(window)==2 and all(type(t) is int for t in window)
            and 0<=window[0]<window[1],"window 需 [首帧,不含末帧]")
    frames = range(*window)
    interval = [f-offset for f in window]
    fps = video_rate(reference)
    info = probe(reference)
    size = (info["width"], info["height"])
    moving, locked = cfg.get("active"), cfg.get("protect")
    require(all(isinstance(d,dict) and d for d in (moving,locked)) and not set(moving)&set(locked),
            "active 与 protect 各需至少一个不同名称的像素区域")
    threshold = cfg.get("threshold",18)
    limit, minimum = cfg.get("maxLeak",.005),cfg.get("minActive",.005)
    require(type(threshold) is int and 0 <= threshold < 255 and finite(limit) and finite(minimum)
            and 0 <= limit < 1 and 0 < minimum <= 1,"请核对阈值")
    shift = cfg.get("testShiftPx",3)
    colors = cfg.get("colorOnly",[])
    require(type(shift) is int and 1 <= shift <= 32 and isinstance(colors,list)
            and all(isinstance(name,str) and name in locked for name in colors),
            "testShiftPx 用 1–32 整数，colorOnly 用只验证颜色的保护区域名数组")
    rest = cfg.get("returnFrames",[])
    require(isinstance(rest,list) and all(type(i) is int and i in frames for i in rest),"returnFrames 应在检查窗口内")
    regions = {**moving,**locked}
    curves = {k:[] for k in regions}
    sensitivity = {k:[] for k in locked if k not in colors}
    def diff(a,b):
        return float(np.mean(np.max(abs(a-b),axis=2)>threshold)) if a.size else 0.0
    for rect in regions.values():
        check_roi(rect,dict(width=size[0],height=size[1]))
    # Compare RGB at native resolution. Keep two frames in memory, decode only
    # the selected proof frames a second time if a sheet is requested.
    with reader(reference,fps,size,rgb_window=interval) as off, reader(take,fps,size,rgb_window=interval) as on:
        for _ in frames:
            left,right=off(),on()
            for name,(x,y,w,h) in regions.items():
                before = left[y:y+h,x:x+w].astype(np.int16)
                after = right[y:y+h,x:x+w]
                curves[name].append(diff(before,after))
                if name in sensitivity:
                    # A patch of flat colour can hide arbitrary motion. Measure
                    # sensitivity in the reference without modifying any images.
                    sensitivity[name].append((diff(before[:,shift:],before[:,:-shift]),
                                              diff(before[shift:],before[:-shift])))
    notes,metrics=[],{}
    sample = set([frames[0],frames[-1], *rest])
    for k,curve in curves.items():
        peak = frames[int(np.argmax(curve))]
        sample.add(peak)
        metrics[k] = dict(peakFrame=peak,peakFraction=round(max(curve),6),
                          samples=[round(x,6) for x in curve])
        if k in sensitivity:
            weak = [i for i,pair in enumerate(sensitivity[k]) if min(pair)<=limit]
            metrics[k]["shiftTest"] = dict(pixels=shift,weakFrames=len(weak),
                     minFractionXY=np.min(sensitivity[k],axis=0).round(6).tolist())
            if weak:
                notes.append(dict(code="insensitive",region=k,frame=frames[weak[0]],
                     message=f"{len(weak)} 帧的保护区无法辨别水平或竖直 {shift}px 位移，换有纹理的交界或轮廓"))
        elif k in locked:
            metrics[k]["colorOnly"] = True
        if k in locked and max(curve)>limit:
            notes.append(dict(code="leak",region=k,frame=peak,message="保护区发生变化，检查权重、穿帮或真实遮挡"))
        if k in moving:
            if max(curve)<minimum:
                notes.append(dict(code="inactive",region=k,message="未测得足够变化，核对动作图层与区域"))
            for f in rest:
                if curve[f-frames[0]]>limit:
                    notes.append(dict(code="return",region=k,frame=f,message="指定回位帧未回到基准"))
    if sheet:
        review = cfg.get("reviewFrames",[])
        require(isinstance(review,list) and all(type(f) is int and f in frames for f in review),
                "reviewFrames 应在检查窗口内")
        sample.update(review)
        require(len(sample)<=50,"检查图不超过 50 对窗口内帧")
        ordered = sorted(sample)
        indices = [f-offset for f in ordered]
        with decoded(reference,indices) as left, decoded(take,indices) as right:
            items=[]
            for a,b,f in zip(left,right,ordered):
                items.extend([(a,cfg.get("crop"),f"OFF:F{f}"),(b,cfg.get("crop"),f"ON:F{f}")])
            mosaic(items,sheet,2,native=bool(cfg.get("crop")))
    return dict(fps=fps,window=window,regions=metrics,notes=notes,
                threshold=threshold,minActive=minimum,maxLeak=limit,checked=len(frames),
                limits="仅对照同机位、同底图和单项开关。变化可能来自真实遮挡或压缩。复看线条、眼尾、回落与主观节奏。")


def compare_plan(cfg, args):
    plan = timeline(args.plan)
    a,b = cfg["window"]
    shot = next((s for s in plan["shots"] if s["frame"]<=a<b<=s["end"]),None)
    require(shot is not None, "开关对照窗口请限定在一个镜头内")
    layers = {l["id"]:l for l in shot.get("layers",[])}
    if shot.get("pngRig"):
        rig_path = args.plan.resolve().parent / shot["pngRig"]
        rig = json.loads(rig_path.read_text(encoding="utf-8"))
        layers.update({part["id"]:{"role":"part"} for group in ("eyes","strands","hems") for part in rig.get(group,[])})
    require(args.freeze and all(k in layers for k in args.freeze),"用 --freeze 指定本镜要关闭的图层")
    if args.solo:
        require(all(layers[k].get("role") in ("actor","part") for k in args.freeze),
                "--solo 只对照人物及部件")
    fps = plan["fps"]
    before = digest(args.plan)
    with tempfile.TemporaryDirectory() as tmp:
        base = ["node",str(Path(__file__).with_name("render.cjs")),str(args.plan.resolve())]
        interval = [str(a/fps),str(min(b/fps,plan["duration"]))]
        opts = ["--lossless","--solo" if args.solo else "--no-text"]
        off,on = (str(Path(tmp)/name) for name in ("off.mkv","on.mkv"))
        freeze = [v for key in args.freeze for v in ("--freeze",key)]
        for path,extra in ((off,freeze),(on,[])):
            subprocess.run(base+[path]+interval+opts+extra,check=True,stdout=subprocess.DEVNULL)
        require(digest(args.plan)==before,"时间表在两次渲染之间发生变化，请重试")
        result = test(cfg,off,on,args.sheet,offset=a)
        result.update(planSha256=before,freeze=args.freeze,solo=args.solo)
        return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("config",type=Path)
    p.add_argument("off",nargs="?")
    p.add_argument("on",nargs="?")
    p.add_argument("--plan",type=Path,help="Render two passes of one shot instead of supplying OFF ON")
    p.add_argument("--freeze",action="append",help="Layer to freeze, repeat for an articulated group")
    p.add_argument("--solo",action="store_true",help="Fix root and camera, hide all non-actors")
    p.add_argument("--sheet")
    p.add_argument("--strict",action="store_true")
    a = p.parse_args()
    try:
        cfg=json.loads(a.config.read_text(encoding="utf8"))
        if a.plan:
            require(not (a.off or a.on),"--plan 与 off/on 二选一")
            window=cfg.get("window") if isinstance(cfg,dict) else None
            require(isinstance(window,list) and len(window)==2 and all(type(f) is int for f in window),
                    "window 需 [首帧,不含末帧]")
            report=compare_plan(cfg,a)
        else:
            require(a.off and a.on and not (a.freeze or a.solo),"提供 off 和 on，或改用 --plan 与 --freeze")
            report=test(cfg,a.off,a.on,a.sheet)
    except (ValueError,OSError,subprocess.CalledProcessError) as exc:
        p.error(str(exc))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if a.strict and report["notes"]:
        raise SystemExit(1)
