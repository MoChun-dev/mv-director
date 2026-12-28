"""Arrange existing storyboard art or exact mid-shot video frames, optionally cropped."""
import argparse
from pathlib import Path
from direction import art_input
from review_common import check_rate, decoded, mosaic, timeline


def look_sheet(master, candidates, dest):
    """Present evidence at three scales. Leave judgement to the art director."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    from review_common import save
    rows = [master, *candidates]
    if len(rows) > 13:
        raise ValueError("每张画法对照墙最多 12 镜，请分批指定 --first 和 --count")
    panel = Image.new("RGB", (1568, len(rows)*340+20), "#10151e")
    draw = ImageDraw.Draw(panel)
    font = ImageFont.load_default(size=16)
    for i, (file, crop, label) in enumerate(rows):
        top = i*340+16
        with Image.open(file) as source:
            im = ImageOps.exif_transpose(source).convert("RGBA")
            canvas = Image.new("RGB", im.size, "#253146")
            canvas.paste(im, (0,0), im)
        if crop is not None:
            if not isinstance(crop,list) or len(crop)!=4 or any(type(v)!=int for v in crop):
                raise ValueError(f"{label} 需 reviewCrop [x,y,w,h]")
            x,y,w,h=crop
            if min(x,y)<0 or min(w,h)<=0 or x+w>im.width or y+h>im.height:
                raise ValueError(f"{label} 裁剪超出 {im.width}x{im.height}")
            detail = canvas.crop((x,y,x+w,y+h))
        else:
            detail = None
        views = [(canvas, "FRAME"), (ImageOps.grayscale(canvas), "VALUE"), (detail, "DETAIL")]
        for col, (view, title) in enumerate(views):
            left = 16 + 516*col
            if view is not None:
                thumb = ImageOps.contain(view, (504, 286), Image.Resampling.LANCZOS)
                panel.paste(thumb, (left+(504-thumb.width)//2, top+(286-thumb.height)//2))
            else:
                title += '   /   NOT SAMPLED'
            draw.text((left,top+294), f"{label}  /  {title}", font=font, fill="#aad9d6")
    save(panel,dest)

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("plan", type=Path)
p.add_argument("out")
p.add_argument("--video", help="CFR export beginning at shot 1, matching project fps")
p.add_argument("--cuts",action="store_true",help="Show frames before and after each cut, 4 columns")
p.add_argument("--crops", action="store_true", help="Use per-shot reviewCrop [x,y,w,h]")
p.add_argument("--look", action="store_true", help="Compare master and shots, full frame / value / reviewCrop")
p.add_argument("--blind", action="store_true", help="Show shots in order without timing or production labels")
p.add_argument("--first", type=int, default=1, help="First shot, counting from 1")
p.add_argument("--count", type=int, default=100)
p.add_argument("--cols", type=int, default=3)
a = p.parse_args()
try:
    plan = timeline(a.plan)
    shots = plan["shots"]
    if sum([a.cuts, a.crops, a.look, a.blind]) > 1:
        p.error("请分别检查 --cuts / --crops / --look / --blind")
    if not 1 <= a.first <= len(shots) or not 1 <= a.count <= 100:
        p.error("检查起始镜号与每页镜头数 (1–100)")
    if a.cuts and (not a.video or a.crops or a.first >= len(shots)):
        p.error("--cuts 需要 --video 和至少一个切点，不能同时用 --crops")
    count = min(a.count,25,len(shots)-a.first) if a.cuts else a.count
    selected = shots[a.first-1:a.first-1+count]
    if a.look:
        if len(selected) > 12:
            p.error("--look 每页最多 12 镜，请用 --first 和 --count 分页")
        master = None
        for s in selected:
            art = art_input(s)
            if art is None:
                art = art_input(plan)
            if not isinstance(art,dict) or not isinstance(art.get("styleMaster"),str) or not art["styleMaster"].strip():
                p.error("--look 需显式指定 artBible.styleMaster 或 styleMaster")
            local = (a.plan.parent / art["styleMaster"]).resolve()
            if "/assets/previews/" in local.as_posix().lower():
                p.error("选择器预览不可作画法母图")
            row = (local, art.get("reviewCrop"), "MASTER")
            if master is not None and row != master:
                p.error("所选镜头使用了不同母图或局部，请用 --first 和 --count 分组查看")
            master = row
    frames, labels, crops, stills = [], [], [], []
    for n, s in enumerate(selected, a.first):
        if a.cuts:
            after = shots[n]
            width = max(1,round(.2*plan["fps"]))
            cut = after["frame"]
            frames.extend([max(s["frame"],cut-width-1),cut-1,cut,min(after["end"]-1,cut+width)])
            labels.extend([f"#{i:02}   {f/plan['fps']:.3f}s   F{f}"
                           for i,f in zip([n,n,n+1,n+1],frames[-4:])])
            crops.extend([None]*4)
            continue
        f = s.get("reviewFrame", (s["frame"] + s["end"])//2)
        if type(f) is not int or not s["frame"] <= f < s["end"]:
            p.error(f"镜头 {n} 的 reviewFrame 应为该镜内的视频绝对帧号")
        frames.append(f)
        labels.append(f"#{n:02}   {s['at']:.3f}s" + (f"   F{f}" if a.video else ""))
        if a.blind:
            labels[-1] = str(len(labels))
        crops.append(s.get("reviewCrop") if a.crops or a.look else None)
        if not a.video:
            file = s.get("proof") or s.get("image")
            if not file:
                p.error(f"镜头 {n} 缺 proof 或 image，请提供原画或使用 --video")
            stills.append(a.plan.parent / file)
    def render(paths):
        items = list(zip(paths,crops,labels))
        if a.look:
            look_sheet(master,items,a.out)
        else:
            mosaic(items,a.out,4 if a.cuts else a.cols)
    if a.video:
        check_rate(a.video, plan["fps"])
        unique = sorted(set(frames))
        with decoded(a.video, unique) as files:
            paths = dict(zip(unique,files))
            render([paths[f] for f in frames])
    else:
        render(stills)
    print(f"镜头 {a.first}–{a.first+len(selected)-1+int(a.cuts)} / {len(shots)}")
except (ValueError, OSError) as e:
    p.error(str(e))
