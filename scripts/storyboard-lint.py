"""Check shot metadata, never infer style from pixels or modify the edit."""
import argparse
from collections import defaultdict
from itertools import groupby
import json
import math
from pathlib import Path
import subprocess
from direction import digest
from review_common import timeline, number
from scene_review import scene_notes
from motion_review import motion_notes
from direction import directing, watch_first
from performance_audit import audit, expression_sheet

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("plan")
p.add_argument("--repeat", type=int, default=3, help="Occurrences before suggesting review")
p.add_argument("--director", action="store_true", help="Review staging, beat actions, camera and coverage")
p.add_argument("--creative", action="store_true", help="Check planned viewer readings and art direction (implies --director)")
p.add_argument("--motion", help="Evaluated motion JSON, enables director review")
p.add_argument("--check-lyrics", action="store_true", help="Require vocal status and check the lyric track")
p.add_argument("--strict", action="store_true", help="Exit 1 if any review notes")
p.add_argument("--score", help="Full score.py report for this exact excerpt")
p.add_argument("--video", help="Decode final clip and inspect event / action regions")
p.add_argument("--audio", help="Compare original audio to --video")
p.add_argument("--page",help="New offline HTML review page linking to --video")
p.add_argument("--embed-video",action="store_true",help="Include the short MP4 or WebM in --page")
p.add_argument("--compare-video",help="Optional earlier edit on the same timebase for the linked review page")
p.add_argument("--annotations",help="Optional viewing notes for --page")
p.add_argument("--sheet", help="New PNG of sampled evidence from --video")
p.add_argument("--acting-sheet",help="New PNG of full frames and expression crops for actual character shots")
p.add_argument("--type-sheet",help="New PNG of each cue's most visible frames against the clean cut")
p.add_argument("--held-video", help="Same final, with PNG controls frozen and all other layers retained")
p.add_argument("--clean-video", help="Same cut without lyrics, for visibility checks")
p.add_argument("--pilot-video", help="Separate short render of direction.pilot, with matching sound")
p.add_argument("--stage-marks", help="Plan and video bound screen-space head and support measurements")
p.add_argument("--acting-review", help="Shot-specific intentional holds or jump cuts after checking the pilot")
a = p.parse_args()
if (a.pilot_video or a.stage_marks or a.acting_review) and not a.creative:
    p.error("动作段复核需 --creative")
if (a.stage_marks or a.acting_review) and not a.video:
    p.error("实测与复核需 --video")
if (a.page or a.sheet or a.audio or a.clean_video) and not a.video:
    p.error("--page, --sheet, --audio and --clean-video require --video")
if a.held_video and not (a.video and a.creative and a.motion):
    p.error("--held-video requires --creative --video --motion")
if a.acting_sheet and not a.video:
    p.error("--acting-sheet requires --video")
if a.type_sheet and not (a.video and a.clean_video):
    p.error("--type-sheet requires --video and --clean-video")
if a.compare_video and (not a.page or a.embed_video):
    p.error("--compare-video requires a linked --page")
if (a.annotations or a.embed_video) and not a.page:
    p.error("--annotations and --embed-video require --page")
if a.video or a.score or a.creative:
    a.director = True
if a.repeat < 2:
    p.error("重复提示阈值至少为 2")
try:
    plan = timeline(a.plan)
except (ValueError, OSError) as e:
    p.error(str(e))

shots = plan["shots"]
notes = []
uses = defaultdict(list)
energy = defaultdict(list)
base = plan.get("style") or next((s["style"] for s in shots if s.get("style")), None)
last, run = None, 0
weak = {"", "展示", "出现", "显示", "淡入", "淡出", "画面", "无"}


def note(code, ids, message):
    notes.append({"code": code, "shots": ids, "message": message})


for n, s in enumerate(shots, 1):
    if s.get("action", "").strip() in weak:
        note("action", [n], "补上观众能看懂的动作或有意静止的理由")
    if s.get("style") and s["style"] != base and not s.get("styleReason", "").strip():
        note("style", [n], f"画法偏离 {base}，核对角色或确认切换范围")
    for key in ("image", "motif", "poseId"):
        value = s.get(key, "").strip()
        if value:
            uses[key, value].append(n)
    camera = s.get("camera", "").strip().lower()
    if any(k in camera for k in ("推进", "推近", "慢推", "快推", "缓推", "push", "zoom in")):
        camera = "push"
    run = run+1 if camera == last else 1
    last = camera
    if camera not in ("", "固定", "静止", "hold", "static", "fixed", "固定机位") and run == a.repeat:
        note("camera", list(range(n-run+1, n+1)), "连续相似运镜 " + camera)
    if s.get("animated") and not s.get("keyPoses"):
        note("poses", [n], "检查主动作是否有可读的关键姿势")
    if s.get("section") and "intensity" in s:
        energy[s["section"]].append((n, s["intensity"], s["end"]-s["frame"]))

for (key, value), ids in uses.items():
    if key == "motif" and all(isinstance(shots[i-1].get("state"), str) and shots[i-1]["state"].strip()
                                  for i in ids) and len({shots[i-1]["state"] for i in ids}) == len(ids):
        continue
    if len(ids) >= a.repeat:
        note(key, ids, f"{value} 重复 {len(ids)} 次，逐次核对新增信息")
for left, right in (("verse", "chorus"), ("主歌", "副歌")):
    if left in energy and right in energy:
        def mean(rows):
            return sum(v*w for _, v, w in rows) / sum(w for _, _, w in rows)
        if abs(mean(energy[left])-mean(energy[right])) < 0.1:
            note("contrast", [r[0] for r in energy[left]+energy[right]], "主副歌计划强度接近，确认是否刻意")
fields = ("action", "camera", "image", "motif", "animated", "intensity", "section",
          "role", "framing", "handoff", "poseId")
coverage = {key: sum(key in s and (not isinstance(s[key], str) or bool(s[key].strip()))
                     for s in shots) for key in fields}
extra = {}


def check_lyrics():
    """Compare the effective text intervals with the shot grid, not audio or pixels."""
    vocals = plan.get("hasVocals")
    mode = plan.get("lyricMode", "dynamic" if vocals else "off")
    if type(vocals) is not bool:
        raise ValueError("请先试听并填写布尔值 hasVocals，不能由空歌词推断为无演唱")
    if mode not in ("off", "static", "dynamic"):
        raise ValueError("lyricMode 应为 dynamic、static 或 off")
    cfg = plan.get("typography", {})
    if not isinstance(cfg, dict):
        raise ValueError("typography 应为对象")
    renderer = cfg.get("renderer", "canvas")
    if renderer not in ("canvas", "custom"):
        raise ValueError("typography.renderer 应为 canvas 或 custom")
    rows = cfg.get("cues")
    if rows is not None and not isinstance(rows, list):
        raise ValueError("typography.cues 应为数组")
    if mode == "off":
        if "lyricMode" not in plan and (any(text.strip() for _,text in plan.get("lyrics", [])) or
                any(isinstance(row,dict) and str(row.get("text","")).strip() for row in rows or [])):
            raise ValueError("存在定时文字但 hasVocals 为 false，复听后核对歌词模式")
        return {"mode": mode, "lines": []}
    if rows is None:
        raw = plan.get("lyrics", [])
        rows = [dict(at=t, text=text, end=raw[i+1][0] if i+1 < len(raw) else plan["duration"])
                for i, (t, text) in enumerate(raw)]
    lines = []
    moving = False
    recipes = []
    fps = plan["fps"]
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not isinstance(row.get("text"), str):
            raise ValueError(f"第 {i} 条歌词缺少文字")
        start, end = row.get("at"), row.get("end")
        if not (number(start) and number(end) and 0 <= start < end <= plan["duration"]):
            raise ValueError(f"第 {i} 条歌词时间无效")
        if not row["text"].strip():
            continue
        first, last = math.ceil(start*fps-1e-9), math.ceil(end*fps-1e-9)
        if first >= last:
            raise ValueError(f"第 {i} 条歌词没有可见帧")
        style = {**cfg, **row}
        onsets = row.get("onsets", [])
        if not isinstance(onsets, list) or not all(number(t) and start <= t < end for t in onsets):
            raise ValueError(f"第 {i} 条歌词词级时间无效")
        tokens = row.get("tokens")
        if tokens is not None and (not isinstance(tokens, list) or
                any(not isinstance(t, str) or not t for t in tokens) or "".join(tokens) != row["text"]):
            raise ValueError(f"第 {i} 条 tokens 拼接必须等于原文")
        if (tokens is not None and "onsets" in row and len(onsets) != len(tokens)) or onsets != sorted(onsets):
            raise ValueError(f"第 {i} 条 onsets 需按词组顺序逐一对应")
        ids = [n for n, shot in enumerate(shots, 1) if shot["frame"] < last and shot["end"] > first]
        lines.append(dict(cue=i, first=first, end=last, shots=ids))
        if renderer == "custom":
            # The project draws these words. Canvas defaults would describe an unrelated render.
            continue
        focus = style.get("focus")
        if focus is not None:
            if (not isinstance(focus, dict) or not tokens or type(focus.get("index")) is not int or
                    not 0 <= focus["index"] < len(tokens)):
                raise ValueError(f"第 {i} 条 focus.index 需对应一个明确的 token")
            hit = focus.get("at")
            if hit is not None and (not number(hit) or not (onsets[focus["index"]] if onsets else start) <= hit < end):
                raise ValueError(f"第 {i} 条强调时间需在该词入场后、清屏前")
            moving |= hit is not None and focus.get("scale")!=1
        moving |= (style.get("enter", "glide") != "cut" or
                   (style.get("hold", "still") != "still" and style.get("amount",1)!=0) or
                   style.get("exit", "fade") != "cut" or len(set(onsets)) > 1)
        if a.director and mode=="dynamic":
            if style.get("blocks") is not None:
                b=style["blocks"]
                if (not tokens or style.get("vertical") or not isinstance(b,list) or len(tokens)!=len(b) or
                    any(not isinstance(r,list) or len(r) not in (3,5) or
                        not all(map(number,r)) or not 0<r[2]<=5 for r in b)):
                    raise ValueError(f"第 {i} 条 blocks 应逐词给出 [x,y,scale] 或 [x,y,scale,fromX,fromY]")
            kind = "blocks" if style.get("blocks") else "column" if style.get("vertical") else "line"
            recipe = (style.get("enter","glide"),style.get("hold","still"),style.get("exit","fade"),
                      kind, (focus or {}).get("scale"),(focus or {}).get("color"),style.get("blocks"),
                      style.get("weight","bold"),style.get("font"),style.get("layer","front"),
                      style.get("x",.5),style.get("y",.73 if plan.get("height",0)>plan.get("width",0) else .82),
                      style.get("size",.1),style.get("color"),
                      (focus or {}).get("index"),style.get("amount",1))
            recipes.append(recipe)
            if len(ids)>1 and recipe[2] in ("scatter","shrink","blur") and last-shots[ids[-1]-1]["frame"]<=max(1,round(.12*fps)):
                note("typeTail",ids[-2:],f"第 {i} 句退场只在下镜留了几帧，核对切点后是否残留小字")
            for field in ("inDur","outDur"):
                if field in style and (not number(style[field]) or style[field]<=0):
                    raise ValueError(f"第 {i} 句 {field} 应为正数")
            if style.get("enter","glide")=="glide" and onsets and end-onsets[-1] < style.get("inDur",min(.5,(end-start)*.4)):
                note("typeLate",ids,f"第 {i} 句的末组未完成入场就清屏")
    if not lines:
        raise ValueError("歌词轨为空，核对 lyrics 或优先使用的 typography.cues")
    if renderer == "custom":
        return {"mode": mode, "lines": lines, "renderer": renderer, "motion": "unverified"}
    if mode == "dynamic" and not moving:
        raise ValueError("全轨静态，请补动态排字。用户指定静态时设 lyricMode 为 static")
    # A different coda must not hide a long uniform verse. Intent silences
    # warnings, but keep the ranges in the report for a real-time comparison.
    repeated = []
    reason = cfg.get("consistencyReason")
    reason = reason.strip() if isinstance(reason, str) else ""
    for recipe, group in groupby(zip(recipes, lines), key=lambda pair: pair[0]):
        chunk = [line for _, line in group]
        if len(chunk) < 4:
            continue
        ids = sorted({n for line in chunk for n in line["shots"]})
        cues = [line["cue"] for line in chunk]
        repeated.append(dict(cues=cues, shots=ids, first=chunk[0]["first"], end=chunk[-1]["end"],
                             enter=recipe[0], hold=recipe[1], exit=recipe[2], reason=reason))
        if not reason:
            note("typeRepeat", ids, f"歌词第 {cues[0]}–{cues[-1]} 条连续同版。挑一句重音对照原速试排，"
                 "检查留白、词组时机和阅读顺序。有意统一可写 typography.consistencyReason")
    return {"mode": mode, "lines": lines, "renderer": renderer, "repeatedRuns": repeated}


if a.check_lyrics or (a.director and ("hasVocals" in plan or "lyricMode" in plan)):
    try:
        extra["lyrics"] = check_lyrics()
        if a.check_lyrics and extra["lyrics"]["mode"] == "dynamic" and extra["lyrics"]["renderer"] == "canvas":
            fields = ("width","height","duration","fps","hasVocals","lyricMode","lyrics","typography","colors")
            payload = {k:plan[k] for k in fields if k in plan}
            run = subprocess.run(["node", str(Path(__file__).with_name("lyrics.cjs")), "--check",
                                  str(Path(a.plan).resolve().parent)], input=json.dumps(payload),
                                 capture_output=True, text=True)
            if run.returncode:
                raise ValueError("内置文字轨 检查失败 " + run.stderr.strip())
            proof = json.loads(run.stdout)
            if proof["cues"] != len(extra["lyrics"]["lines"]):
                raise ValueError("内置文字轨 与时间表的歌词句数不同")
            extra["lyrics"]["trackAudit"] = proof
    except (ValueError, OSError) as e:
        p.error(str(e))
elif a.director and ("audio" in plan or plan.get("lyrics") == []):
    note("vocals", [], "试听后标记 hasVocals 并运行 --check-lyrics，空轨不能说明无人声")
if a.director or a.motion:
    try:
        extra["accents"] = scene_notes(shots, a.repeat, note, plan["fps"])
        extra["motion"] = motion_notes(plan, a.motion, note, creative=a.creative)
        extra["direction"] = directing(plan, note, a.score, creative=a.creative)
        if "figureChecks" in plan:
            from proportions import compare
            extra["figures"] = compare(plan["figureChecks"],Path(a.plan).resolve().parent,note,len(shots))
        measured = {m["shot"] for g in extra.get("figures",[]) for m in g["poses"]}
        missed = [n for n,s in enumerate(shots,1) if (s.get("fullBody") is True or
                  s.get("poseId") and s.get("framing","").strip() in ("人物全景","全身","全身远景","全身像","full body"))
                  and n not in measured and not s.get("figureReason","")]
        if missed:
            note("figureReference",missed,"全身新画请与母图等高看头部外框、肩腰和落脚点。无同角度全身参照可写 figureReason")
        extra["direction"]["planSha256"] = digest(a.plan)
        trace = json.loads(Path(a.motion).read_text(encoding="utf8")) if a.motion else {}
        for field,file in (("planSha256",a.plan),("videoSha256",a.video),("heldVideoSha256",a.held_video)):
            if file and field in trace and trace[field] != digest(file):
                raise ValueError(f"曲线与当前文件不符 ({field})，请重新导出")
        if a.score and a.audio:
            source = json.loads(Path(a.score).read_text(encoding="utf8")).get("sourceSha256")
            if source and digest(a.audio) != source:
                raise ValueError("score 音源与 --audio 文件不符")
        extra["evidence"] = dict(plan=True, score=bool(a.score), curves=any(
                                   rec.get("parts") or rec.get("cels") or rec.get("contacts") or rec.get("planes")
                                   for rec in trace.get("shots",{}).values()),
                                 decoded=False, audioCompared=False, humanReview="required",
                                 traceBound=bool(a.video and "planSha256" in trace and "videoSha256" in trace))
        if a.creative or any("pngRig" in s for s in shots):
            issues = {i for n in notes if n["code"] in {"missingPart", "staticPart", "rigidParts",
                      "missingCels", "poseCoverage", "lead"} for i in n["shots"]}
            extra["performance"] = audit(plan, Path(a.plan).resolve().parent, trace,
                extra["evidence"]["traceBound"], bool(a.video and a.creative), note, issues)
        if a.video:
            from part_checks import review_cutouts
            review_cutouts(shots, Path(a.plan).resolve().parent, note)
            from screen_review import inspect
            extra["screen"] = inspect(plan, extra, a, note)
            extra["evidence"].update(decoded=True, audioCompared=bool(a.audio))
            png = [i for i,s in enumerate(shots,1) if s.get("pngRig")]
            if a.creative and png and not a.held_video:
                note("missingHeld",png,"还需本次合成仅冻结 PNG 局部的 --held-video。内置时间表可直接运行 finish.py")
                extra["evidence"]["pngScreenCompared"] = False
                for key in ("unresolved","blocking"):
                    extra["performance"][key] = sorted(set(extra["performance"][key]).union(png))
            if a.held_video:
                from screen_review import check_held
                from face_review import FaceReview
                registrations={}
                for n in png:
                    data=trace.get("shots",{}).get(str(n),{})
                    if n not in extra["performance"]["unresolved"] and data.get("pngFace"):
                        registrations[n]=FaceReview(Path(a.plan).resolve().parent,shots[n-1],data,
                                                     (plan["width"],plan["height"]))
                from blink_proof import ScreenLids
                for n,shot in enumerate(shots,1):
                    data=trace.get("shots",{}).get(str(n),{})
                    if "eyeLids" in data and n not in extra["performance"]["unresolved"]:
                        if not extra["evidence"]["traceBound"] or "heldVideoSha256" not in trace:
                            raise ValueError("eyeLids 需绑定本版计划、成片及冻结版")
                        registrations[n]=ScreenLids(data,shot,plan)
                checks = check_held(plan, a.video, a.held_video, note,registrations=registrations)
                extra["screen"]["heldComparison"] = checks
                extra["evidence"]["pngScreenCompared"] = bool(png)
                for row in checks:
                    if not row["peakPixels"] or row.get("face",{}).get("blocking"):
                        for key in ("unresolved","blocking"):
                            if row["shot"] not in extra["performance"][key]:
                                extra["performance"][key].append(row["shot"])
            if a.acting_sheet:
                extra["actingSheet"] = expression_sheet(plan,a.video,trace,extra["motion"]["reviewShots"],a.acting_sheet)
        if a.creative:
            from blink_policy import check as check_blinks
            check_blinks(plan,extra,bool(a.video),note)
            from art_evidence import verify_plates, verify_cutouts
            extra["cutouts"] = verify_cutouts(plan, Path(a.plan).resolve().parent, extra["performance"], note)
            extra["artBudget"] = verify_plates(plan, Path(a.plan).resolve().parent,
                                               bool(a.video), extra["performance"], note)
            from sequence_review import assess
            assess(plan, extra, a, note, trace)
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        p.error(str(e))
    for key, prompt in (("role", "这镜让观众新知道或感受到什么？"),
                        ("framing", "标明景别，检查连续人脸近景和空镜的安排"),
                        ("handoff", "下一镜接什么动作、视线或声音？")):
        missing = [i for i, s in enumerate(shots, 1)
                   if not s.get(key, "").strip() and not (key == "handoff" and i == len(shots))]
        if missing:
            note(key, missing, prompt)
    for key in ("camera", "motif", "animated"):
        if not coverage[key]:
            note("coverage", [], f"未标 {key}，无法核对相关问题")
    if not (coverage["image"] or coverage["poseId"] or any(s.get("layers") or s.get("pngRig") for s in shots)):
        note("coverage", [], "未标 image 或 poseId，无法核对原画复用")
    first = 0
    sizes = [s.get("framing", "").strip().lower() for s in shots]
    for end in range(1, len(sizes)+1):
        if end == len(sizes) or sizes[first] != sizes[end]:
            if sizes[first] and end-first >= a.repeat:
                note("framing", list(range(first+1, end+1)),
                     f"连续{sizes[first]}，确认是否需要保留同景别、切局部或留空镜")
            first = end
if a.page:
    from review_page import write_page
    try:
        write_page(plan, {**extra,"notes":notes}, a)
    except (ValueError,OSError) as e:
        p.error(str(e))
first = {"watchFirst":watch_first(plan, extra)} if a.creative else {}
print(json.dumps({"shots": len(shots), **first, "baseStyle": base, "fields": coverage, **extra, "notes": notes},
                 indent=2, ensure_ascii=False))
# A declared final lyric review must not silently pass a clean or empty cut.
if a.check_lyrics and a.video and extra["lyrics"]["mode"] == "dynamic":
    if not a.clean_video or any(n["code"] == "missingTextPixels" for n in notes):
        raise SystemExit(1)
if extra.get("performance",{}).get("blocking"):
    raise SystemExit(1)
if a.pilot_video and not extra["sequence"]["pilot"]["ok"]:
    raise SystemExit(1)
if notes and a.strict:
    raise SystemExit(1)
