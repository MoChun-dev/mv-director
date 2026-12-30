"""Shared preflight for sound events, acting beats and shot-to-shot progression."""
from bisect import bisect_right
from collections import Counter, defaultdict
import json
import math
import re
from pathlib import Path


def digest(file):
    import hashlib
    h = hashlib.sha256()
    with Path(file).open("rb") as stream:
        for block in iter(lambda: stream.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def text(x):
    return isinstance(x, str) and bool(x.strip())


def art_input(item):
    """One scope, same precedence as production.mjs. A deliberate text-only bible is final."""
    if item.get("artBible") is not None:
        return item["artBible"]
    if item.get("styleMaster") is not None:
        return {"styleMaster": item["styleMaster"]}
    return None


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_roi(rect, plan):
    require(isinstance(rect, list) and len(rect) == 4 and all(type(v) is int for v in rect)
            and min(rect[:2]) >= 0 and min(rect[2:]) > 0 and
            rect[0]+rect[2] <= plan.get("width", math.inf) and
            rect[1]+rect[3] <= plan.get("height", math.inf), "roi 用成片像素 [x,y,w,h]，不可越界")


def bind(plan):
    """Derive shot-local markers in memory. Source musicEvents stay independent of cuts."""
    shots, fps = plan["shots"], plan["fps"]
    starts = [s["frame"] for s in shots]
    end = shots[-1]["end"]
    events = plan.get("musicEvents", [])
    require(isinstance(events, list), "musicEvents 应为数组")
    ids = set()
    for i, row in enumerate(events, 1):
        err = f"音乐事件 {i} "
        require(isinstance(row, dict) and all(text(row.get(k)) for k in ("id", "sound", "event", "via")),
                err + "需 id、sound、event、via")
        require(row["id"] not in ids, err + "id 重复")
        ids.add(row["id"])
        t, offset = row.get("at"), row.get("offsetFrames", 0)
        require(finite(t) and 0 <= t < plan["duration"] and type(offset) is int,
                err + "at 用片内秒，offsetFrames 用整数帧")
        require(row["via"] in {"action", "cut", "type", "scene", "space", "light", "hold"}, err + "via 无效")
        target = min(end-1, math.floor(t*fps+.5))
        frame = target + offset
        require(0 <= frame < end, err + "画面落点越界")
        if "roi" in row:
            check_roi(row["roi"], plan)
        s = shots[bisect_right(starts, frame)-1]
        if "peak" in row:
            peak=row["peak"]
            require(row["via"]=="action" and isinstance(peak,dict) and text(peak.get("part")) and
                    peak.get("measure") in ("minX","maxX","minY","maxY","speed") and
                    type(peak.get("radius")) is int and peak["radius"]>0 and
                    isinstance(s.get("performance"),dict) and isinstance(s["performance"].get("lead"),list) and
                    peak["part"] in s["performance"]["lead"],
                    err+"peak 需主部位 part、measure 与正整数搜索半径 radius，单位为帧")
        cues = s.setdefault("accents", [])
        require(isinstance(cues, list), "accents 应为数组")
        cues.append(dict(frame=frame-s["frame"], via=row["via"], event=row["event"],
                         targetFrame=target, musicId=row["id"], sound=row["sound"],
                         offsetFrames=offset, **({"peak":row["peak"]} if "peak" in row else {}), **({"roi": row["roi"]} if "roi" in row else {})))
    for n, s in enumerate(shots, 1):
        if events and s.get("accents"):
            require(all(isinstance(c, dict) and type(c.get("frame")) is int for c in s["accents"]),
                    f"镜头 {n} 请核对 accents")
            s["accents"].sort(key=lambda c:c["frame"])
        if "performance" not in s:
            continue
        p = s["performance"]
        err = f"镜头 {n} performance "
        require(isinstance(p, dict) and p.get("mode") in ("cel", "rig", "snap"), err+"mode 用 cel / rig / snap")
        lead, keys = p.get("lead"), p.get("keys")
        require(isinstance(lead, list) and lead and all(map(text, lead)) and len(set(lead)) == len(lead),
                err+"lead 列出主表演部位")
        require(isinstance(keys, list) and len(keys) >= 2, err+"keys 至少有起始和结果")
        prev = -1
        for k in keys:
            require(isinstance(k, list) and len(k) == 2 and type(k[0]) is int and
                    prev < k[0] < s["end"]-s["frame"] and text(k[1]), err+"keys 需递增的 [镜内帧,姿势]")
            prev = k[0]
        if "roi" in p:
            check_roi(p["roi"], plan)
        s.setdefault("animated", True)
        s.setdefault("motionParts", lead)
        s.setdefault("keyPoses", [pose for _, pose in keys])


def verify_score(plan, score):
    require(isinstance(score, dict), "score 应为对象")
    for k, v in (("fps",plan["fps"]),("start",plan.get("start",0)),("duration",plan["duration"])):
        require(finite(score.get(k)) and abs(score[k]-v) < 1e-7,
                f"score.{k} 与当前时间表不符，请按最终范围重跑 score.py")
    energy = score.get("energy")
    require(isinstance(energy, list) and len(energy) == plan["shots"][-1]["end"]
            and all(finite(e) and 0 <= e <= 1 for e in energy), "score.energy 未覆盖成片或值无效")
    return dict(start=score["start"], duration=score["duration"], frames=len(energy),
                beatSource=score.get("beatSource", "unknown"))


def audience(plan, events, note, requested):
    """Join a proposed audience reading to the visible result, never grade it."""
    brief = plan.get("treatment")
    if brief is None:
        if requested:
            note("treatment", [], "缺观众视角。先试读开头、转折和余韵，再对照实际画面")
        return None
    require(isinstance(brief, dict) and brief.get("mode") in ("story", "visual", "performance"),
            "treatment.mode 用 story、visual 或 performance")
    points = brief.get("steps")
    require(isinstance(points, list) and points, "treatment.steps 需按放映顺序列出关键时刻")
    by_id = {e["musicId"]: e for e in events if "musicId" in e}
    shown, result = set(), []
    for i, step in enumerate(points, 1):
        err = f"treatment.steps 第 {i} 项"
        require(isinstance(step, dict) and text(step.get("cue")) and text(step.get("read")),
                err+" 需 cue、read")
        cue = step["cue"]
        require(cue in by_id and cue not in shown, err+" 必须指向未用的 musicEvents.id")
        e = by_id[cue]
        n = e["shot"]
        row = plan["shots"][n-1].get("rowId", f"shot_{n}")
        require(not result or e["frame"] > result[-1]["frame"], err+" 应按画面实际落点严格递增")
        if "rowId" in step and step["rowId"] != row:
            note("readingMoved", [n], f"{cue} 已落到 {row}，核对剪点和原先希望观众看到的动作")
        if "recalls" in step:
            require(text(step["recalls"]) and step["recalls"] in shown,
                    err+" 的 recalls 应指向已经出现的步骤 cue")
        if step["read"].strip() == e["event"].strip():
            note("readingCopy", [n], "观众感受与可见动作同文。核对到底改变了什么")
        result.append(dict(cue=cue, frame=e["frame"], shot=n, rowId=row, sound=e["sound"],
                           visible=e["event"], read=step["read"], recalls=step.get("recalls")))
        shown.add(cue)
    if requested and len(result) < 2 and len(plan["shots"]) > 1:
        note("readingSpan", [], "只标了一处，缺前后对照")
    if requested and not text(brief.get("risk")):
        note("readingRisk", [], "写出最可能误读或失去焦点的一处，去掉说明复看")
    return dict(mode=brief["mode"], steps=result, risk=brief.get("risk"), review="human")


def directing(plan, note, score_path=None, creative=False):
    shots, fps = plan["shots"], plan["fps"]
    events, actions, states = [], [], defaultdict(list)
    risks = []
    for n, s in enumerate(shots, 1):
        local = s.get("accents", [])
        for cue in local:
            at = cue["frame"]+s["frame"]
            events.append(dict(shot=n, frame=at, **{k:v for k,v in cue.items() if k != "frame"}))
            if cue["via"] == "cut" and cue["frame"]:
                note("offCut", [n], f"标为切镜的第 {at} 帧不在切点，请核对声音或表现方式")
        if s.get("motif"):
            states[s["motif"]].append([n, s.get("state", "")])
        p = s.get("performance", {})
        if p:
            if not s["animated"] or not set(p["lead"]) <= set(s["motionParts"]):
                note("lead", [n], "主动作部位未纳入动画或 motionParts")
            if p["mode"] == "snap" and not text(p.get("reason")):
                note("snapReason", [n], "跳姿需交代节奏或叙事意图")
            if p["mode"] == "cel" and len(set(s[1] for s in p["keys"])) < 3:
                note("breakdown", [n], "连续换姿缺过渡姿势；有意跳切可用 snap 并说明理由")
            if p["mode"] == "cel" and not text(p.get("anchor")):
                note("anchor", [n], "同机位连续原画请指定对位支点，核对比例和朝向")
            if not any(c["via"] in ("action", "hold") for c in local):
                note("actingBeat", [n], "主动作尚未绑定声音或有意留拍")
            actions.append(dict(shot=n, mode=p["mode"], lead=p["lead"], anchor=p.get("anchor"),
                                poses=[dict(frame=s["frame"]+f, pose=name) for f, name in p["keys"]]))
        elif s.get("animated") and plan.get("musicEvents"):
            note("actingPlan", [n], "有表演但缺 performance；有意定格可标 animated:false 和 stillReason")
        layers = s.get("layers")
        if layers is not None:
            require(isinstance(layers, list) and all(isinstance(l, dict) and text(l.get("id")) for l in layers),
                    f"镜头 {n} layers 应为有 id 的图层数组")
            if s.get("sceneMode") == "2.5d" and len([l for l in layers if l.get("role","plane") == "plane"]) < 2:
                note("scenePlanes", [n], "视差场景只提供了一层环境，复核前后景与遮挡")
        # Prefer physical interaction and acting over effect count. A director can
        # position the test explicitly on a harder action with pilotFrame.
        contacts = s.get("contactFrames", [])
        hits = [c["frame"] for c in local if c["via"] == "action"]
        risk = (8*bool(contacts) + 4*bool(p or s.get("animated")) + 2*(p.get("mode") in ("cel","rig"))
                + min(3, len(p.get("lead",s.get("motionParts",[])))) + 2*(s.get("sceneMode") == "3d")
                + min(2,len(hits)))
        key = (contacts or hits or [k[0] for k in p.get("keys",[])[1:]] or [(s["end"]-s["frame"])//2])[0]
        risks.append((risk,-n,s["frame"]+key))
    if len(events) >= 3 and all(e["via"] == "cut" for e in events) and not text(plan.get("cutOnlyReason")):
        note("cutOnly", sorted(set(e["shot"] for e in events)), "所有落点都在切镜；复核镜内动作与停顿，纯剪辑可注明 cutOnlyReason")
    for name, seq in states.items():
        if len(seq) > 1 and any(x[1] for x in seq) and (not all(text(x[1]) for x in seq) or
                                                       len(set(x[1] for x in seq)) == 1):
            note("motifState", [x[0] for x in seq], f"重复意象 {name} 的变化或留白待核")
    risk, neg, center = max(risks)
    total = shots[-1]["end"]
    if "pilotFrame" in plan:
        center = plan["pilotFrame"]
        require(type(center) is int and 0 <= center < total, "pilotFrame 用片内帧")
        neg = -next(i for i,s in enumerate(shots,1) if s["frame"] <= center < s["end"])
    length = min(total, max(1, round(4*fps)))
    first = min(total-length, max(0,center-length//2))
    pilot = dict(shot=-neg, focus=center, first=first, end=first+length, startSeconds=first/fps,
                 endSeconds=min(plan["duration"], (first+length)/fps))
    out = dict(events=events, acting=actions, motifStates=states, pilot=pilot,
               byType=dict(Counter(e["via"] for e in events)))
    if creative:
        out["audience"] = audience(plan, events, note, creative)
        base = art_input(plan)
        require(base is None or isinstance(base, dict), "artBible 应为对象")
        gaps = defaultdict(list)
        for i, shot in enumerate(shots, 1):
            art = art_input(shot)
            if art is None:
                art = base
            if art is None:
                if len(shots)>1 and any(shot.get(k) for k in ("characterIds","poseId","artBrief","image")):
                    gaps["lookPlan"].append(i)
                continue
            require(isinstance(art, dict), f"镜头 {i} artBible 应为对象")
            if not any(text(art.get(k)) for k in ("line", "shading", "texture", "composition")):
                gaps["lookRules"].append(i)
            if not text(art.get("styleMaster")) and not text(art.get("textOnlyReason")):
                gaps["lookAnchor"].append(i)
            if (base and art.get("styleMaster") != base.get("styleMaster")
                    and not text(shot.get("styleReason"))):
                gaps["lookSwitch"].append(i)
        for code, why in {
            "lookPlan": "跨镜有原画或姿势但未记录 artBible，核对实际画法输入。纯程序构图按需复核",
            "lookRules": "写出母图上可观察的稳定画法，不能只靠风格名或颜色",
            "lookAnchor": "先立本片画法母图，仅能传文字时记录原因",
            "lookSwitch": "单镜替换了画法基准，核对有意切换的原因与回归点",
        }.items():
            if gaps[code]:
                note(code, gaps[code], why)
    if score_path:
        out["score"] = verify_score(plan, json.loads(Path(score_path).read_text(encoding="utf8")))
    return out


def watch_first(plan, report):
    """Surface questions from the local notes without feeding references to art jobs."""
    shots=plan["shots"]
    pilot=report["direction"]["pilot"]
    summary=dict(pilotShot=pilot["shot"], frames=[pilot["first"],pilot["end"]],
                 unresolved=report.get("performance",{}).get("unresolved",[]), tryEdits=[])
    perf=report.get("performance",{})
    coverage=perf.get("blinkCoverage",{})
    if coverage.get("blocking"):
        summary["blinks"]=[dict(actor=r["actor"],seconds=r["visibleSeconds"],minimum=r["minimum"],
                              credit=r["credited"],longest=r["longestGapSeconds"],tryWindows=r["candidateWindows"])
                           for r in coverage["actors"] if r["visibleSeconds"]]
    if report.get("cutouts",{}).get("blocking"):
        summary["cutouts"]=report["cutouts"]["blocking"]
    if "sequence" in report:
        seq=report["sequence"]
        summary.update(pilotRequired=seq["pilotRequired"],sequenceIssues=[
            dict(code=r["code"],shots=r["shots"]) for r in seq["issues"] if not r.get("review")])
    notes=Path(__file__).resolve().parents[1]/"references/shot-examples.md"
    if not notes.is_file():
        return summary
    # The artist maintains the short exercise next to its full breakdown.
    cards={}
    current=None
    for line in notes.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            current=line[3:5]
        if current and line.startswith("**试剪**"):
            cards[current]=line.removeprefix("**试剪**").strip()
    def offer(key, ids):
        if key in cards and ids and len(summary["tryEdits"])<2:
            summary["tryEdits"].append(dict(source="references/shot-examples.md",section=key,
                shots=sorted(set(ids)),experiment=cards[key]))
    phrases=defaultdict(list)
    cfg=plan.get("typography")
    rows=cfg.get("cues") if isinstance(cfg,dict) else None
    for line in report.get("lyrics",{}).get("lines",[]):
        j=line["cue"]-1
        words=rows[j]["text"] if rows is not None else plan["lyrics"][j][1]
        phrase=re.sub(r"[^\w]+","",words.casefold())
        if phrase:
            phrases[phrase].append(line)
    repeated=max(phrases.values(),key=len,default=[])
    if len(repeated)>1:
        offer("03",[i for line in repeated for i in line["shots"]])
    seq=report.get("sequence",{})
    long_pose=max((row for row in seq.get("widePoses",[]) if row.get("compare")),
                  key=lambda row:row["frames"],default=None)
    if long_pose:
        summary["widePose"]=long_pose
        offer("06",long_pose["shots"])
    elif seq.get("styleSpans"):
        entry=seq["styleSpans"][0]
        offer("06",entry["shots"]+([entry["returnShot"]] if entry["returnShot"] else []))
    matches=[i for i,s in enumerate(shots,1) if s.get("matchOut")]
    offer("02",matches+[i+1 for i in matches if i<len(shots)])
    cast=defaultdict(list)
    poses=defaultdict(list)
    for n,s in enumerate(shots,1):
        ids=s.get("characterIds")
        if isinstance(ids,list):
            for name in ids:
                if text(name):
                    cast[name].append(n)
        if text(s.get("poseId")):
            poses[s["poseId"]].append(n)
    reused=max(poses.values(),key=len,default=[])
    if len(reused)>1:
        offer("04",reused)
    shared=Counter(n for ids in cast.values() for n in set(ids))
    if len(cast)>=3 and any(c>=3 for c in shared.values()) and len(shared)>2:
        offer("05",shared)
    elif len(cast)>=2 and len(shared)>1:
        offer("01",shared)
    return summary
