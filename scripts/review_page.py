"""Write an offline review index next to a local edit. All annotation text is inert."""
import base64
import json
import math
import os
from pathlib import Path
from urllib.parse import quote
from direction import require, text, finite


def write_page(plan, report, args):
    out = Path(args.page)
    require(out.suffix.lower()==".html","审片页使用新的 .html 文件")
    fps = plan["fps"]
    total = plan["shots"][-1]["end"]
    groups = {}
    if args.annotations:
        annotations = json.loads(Path(args.annotations).read_text(encoding="utf-8"))
        require(isinstance(annotations,list),"审片笔记用数组")
        notes = []
        for row in annotations:
            require(isinstance(row,dict) and text(row.get("title")) and text(row.get("note"))
                    and finite(row.get("at")) and 0<=row["at"]<plan["duration"],
                    "审片笔记逐项提供片内秒 at、title 和 note")
            notes.append([min(total-1,math.floor(row["at"]*fps+.5)),row["title"],row["note"]])
        if notes:
            groups["审片笔记"] = sorted(notes,key=lambda r:r[0])
    shots = [[s["frame"],s.get("action") or f"镜头 {n}",
              " · ".join(t for t in (s.get("framing"),s.get("role"),s.get("handoff")) if text(t))]
             for n,s in enumerate(plan["shots"],1)]
    groups["分镜"] = shots
    art = report.get("artBudget",{})
    if art.get("reuses"):
        links = {r["id"]: r for r in art["reuses"]}
        names = {"print":"换画法","performance":"重排表演","crop":"重新取景","return":"回到原姿",
                 "layers":"分层重组","hold":"延长停顿"}
        gallery = []
        for plate in art["plates"]:
            for n in plate["shots"]:
                use = links.get(plan["shots"][n-1].get("rowId"))
                label = names[use["via"]] if use else "主原画"
                detail = use["reveal"] if use else shots[n-1][1]
                if use:
                    detail += " · " + {"sameInput":"已核对文件和裁片","mismatch":"底图或裁片不同"}.get(
                        use.get("sourceCheck"),"另核实际来源")
                gallery.append([shots[n-1][0],f"镜头 {n} · {label} {plate['id']}",detail])
        if gallery:
            groups["原画复用"] = sorted(gallery)
    exposure = []
    for row in report.get("screen",{}).get("heldComparison",[]):
        face = row.get("face",{})
        for event in face.get("blinkEvents",[]):
            exposure.append([event["frame"],f"镜头 {row['shot']} · 眨眼",
                f"F{event['before']} 睁眼，F{event['closed'][0]}–{event['closed'][-1]} 合眼，F{event['after']} 再睁。"])
        for kind,title in (("half","半闭"),("lids","闭眼"),("strands","发束")):
            peaks = [r for r in face.get(kind,{}).values() if r.get("frame") is not None]
            if not peaks:
                continue
            peak=max(peaks,key=lambda r:r["peakPixels"])
            exposure.append([peak["frame"],f"镜头 {row['shot']} · {title}",
                "局部与冻结版的差异较大。逐帧查看前后落点和遮挡。"])
    if exposure:
        groups["眼睑与发束"]=sorted(exposure)
    events = []
    for e in report["direction"]["events"]:
        offset = e.get("offsetFrames",0)
        sound = e.get("sound") or {"action":"动作","hold":"停留","cut":"切镜","type":"文字",
                       "light":"光线","scene":"环境","space":"空间"}.get(e["via"],e["via"])
        if offset:
            sound += f" · 画面{offset:+}帧"
        events.append([e["frame"],e.get("event") or e["via"],sound])
    if events:
        groups["音乐落点"] = events
    lines=report.get("lyrics",{}).get("lines",[])
    if lines:
        words=plan.get("typography",{}).get("cues")
        if words is None:
            words=[dict(text=text) for _,text in plan.get("lyrics",[])]
        samples={c["cue"]:c["reviewFrame"] for c in report.get("screen",{}).get("lyricComparison",[])}
        groups["歌词"]=[[samples.get(row["cue"],row["first"]),words[row["cue"]-1]["text"],
                       f'第 {row["cue"]} 句 · {row["first"]/fps:.2f}–{row["end"]/fps:.2f} 秒']
                       for row in lines]
    repeats = report.get("lyrics", {}).get("repeatedRuns", [])
    if repeats:
        groups["连续同版"] = [
            [r["first"], f'歌词 {r["cues"][0]}–{r["cues"][-1]}',
             " / ".join(str(r[k]) for k in ("enter", "hold", "exit")) + " · " +
             (r["reason"] or "对照关键词落点与构图，保留更好读的一版")]
            for r in repeats]
    acting = report["direction"].get("acting", [])
    if acting:
        groups["表演复核"] = [
            [pose["frame"],
             f'镜头 {item["shot"]} · {pose["pose"]}',
             shots[item["shot"]-1][1] + " · " + "、".join(item["lead"])]
            for item in acting for pose in item["poses"]]
    differences=report.get("screen",{}).get("heldComparison",[])
    if differences:
        groups["局部对照"]=[
            [row["roiPeakFrame"] if row["roiPeakFrame"] is not None else row["peakFrame"] or shots[row["shot"]-1][0],
             f"镜头 {row['shot']} · "+("表演区域" if row["roiPeakFrame"] is not None else "全画面"),
             "切换成片和冻结版，比较同一时刻的视线与发梢，再逐帧检查接缝。"]
            for row in differences]
    seq=report.get("sequence",{})
    if seq.get("widePoses"):
        groups["全身停留"]=[
            [r["first"],f'{r["actor"]} · {r["frames"]} 帧 / {r["seconds"]:.2f} 秒',
             ("原画外框投影在画内，另查实际遮挡" if r["basis"]=="projectedBase" else "按计划镜长，未量出完整轮廓")
             + (f' · 较长，其他段中位数 {r["peerMedianFrames"]} 帧，比较提前切近和保留' if r.get("compare") else "")]
            for r in seq["widePoses"]]
    if seq.get("styleSpans"):
        changes=[]
        for row in seq["styleSpans"]:
            changes.append([row["first"],"计划切换画法","按同一焦点对照原画与换画稿，看人物是否仍可辨认"])
            if row["returnShot"]:
                changes.append([shots[row["returnShot"]-1][0],"计划回到主画法","复看剪点两侧的轮廓、方向与明暗"])
        groups["画法切换"]=changes
    if seq.get("pilotRequired"):
        test=report["direction"]["pilot"]
        groups["必测动作段"]=[[test["first"],"短测起点",f'第 {test["first"]} 至 {test["end"]-1} 帧'],
            [test["focus"],"动作交接","看上一镜最后一帧和这一镜第一帧"]]
    if seq.get("cuts"):
        groups["换姿落点"]=[[r["frame"],r["actor"]+" · "+("、".join(r["flags"]) or "已量取"),
            f'头部位移 {r["headDelta"]} px · 头宽倍率 {r["widthRatio"]} · 脚位移 {r["footDelta"]} px'
            if "headDelta" in r else "尚无落点记录"] for r in seq["cuts"]]
    if seq.get("camera"):
        groups["机位"]=[[r["peakFrame"] if r["peakFrame"] is not None else shots[r["shot"]-1][0],
            r["reveal"], f'镜头 {r["shot"]} · 峰值附近，尾部停留 {r["settledFrames"]} 帧'] for r in seq["camera"]]
    if report["notes"]:
        groups["待核对"] = [[shots[n-1][0],row["code"],row["message"]]
                            for row in report["notes"] for n in (row.get("shots") or [1])]
    def linked(file):
        return quote(os.path.relpath(Path(file).resolve(),out.resolve().parent).replace(os.sep,"/"),safe="/")
    path = linked(args.video)
    alternatives = []
    if not args.embed_video:
        for field, label in (("held_video","冻结局部"), ("clean_video","无字"), ("compare_video","上一版")):
            file = getattr(args,field,None)
            if not file:
                continue
            if field=="compare_video":
                from screen_review import reader
                with reader(file,fps,(plan["width"],plan["height"]),total) as get:
                    for _ in range(total):
                        get()
            alternatives.append(dict(label=label,src=linked(file)))
    if args.embed_video:
        require(Path(args.video).suffix.lower() in (".webm",".mp4"),"内嵌视频支持 MP4 和 WebM")
        path = "data:video/"+Path(args.video).suffix.lower()[1:]+";base64,__LOCAL_MOVIE__"
    data = dict(title=Path(args.video).stem,src=path,width=plan["width"],height=plan["height"],
                fps=fps,frames=total,start=plan.get("start",0),groups=groups,alternatives=alternatives)
    template = (Path(__file__).resolve().parents[1]/"assets"/"review.html").read_text(encoding="utf8")
    payload = json.dumps(data,ensure_ascii=True,separators=(",",":")).replace("<",r"\u003c")
    out.parent.mkdir(exist_ok=True,parents=True)
    html = template.replace("/*MV_DATA*/null",payload)
    with out.open("x",encoding="utf8") as f:
        if args.embed_video:
            # Stream complete base64 blocks. Split only the known src property.
            marker = '"src":"'+path+'"'
            before,after = html.split(marker,1)
            f.write(before+marker.split("__LOCAL_MOVIE__")[0])
            with Path(args.video).open("rb") as movie:
                for chunk in iter(lambda: movie.read(3*65536),b""):
                    f.write(base64.b64encode(chunk).decode("ascii"))
            f.write('"'+after)
        else:
            f.write(html)

