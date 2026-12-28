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
    if report["notes"]:
        groups["待核对"] = [[shots[n-1][0],row["code"],row["message"]]
                            for row in report["notes"] for n in (row.get("shots") or [1])]
    path = quote(os.path.relpath(Path(args.video).resolve(),out.resolve().parent).replace(os.sep,"/"),safe="/")
    if args.embed_video:
        require(Path(args.video).suffix.lower() in (".webm",".mp4"),"内嵌视频支持 MP4 和 WebM")
        path = "data:video/"+Path(args.video).suffix.lower()[1:]+";base64,__LOCAL_MOVIE__"
    data = dict(title=Path(args.video).stem,src=path,width=plan["width"],height=plan["height"],
                fps=fps,frames=total,start=plan.get("start",0),groups=groups)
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

