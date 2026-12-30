"""Check actors across shot boundaries. Frame intervals are half-open, shot ids start at one."""
from collections import defaultdict
import json
from pathlib import Path

from direction import digest, finite, require, text
from performance_audit import character


WIDE = {"全景", "人物全景", "全身", "全身远景", "全身像", "full body", "wide", "wide shot", "long shot"}


def runs(numbers):
    group = []
    for n in numbers:
        if group and n != group[-1]+1:
            yield group
            group = []
        group.append(n)
    if group:
        yield group


def cast(shots):
    actors = defaultdict(list)
    for n, shot in enumerate(shots, 1):
        if not character(shot):
            continue
        ids = shot.get("characterIds") or ["?"]
        require(isinstance(ids, list) and all(map(text, ids)) and len(set(ids)) == len(ids),
                f"镜头 {n} characterIds 应为不重复的人名数组")
        for name in ids:
            actors[name].append(n)
    return actors


def wide(shot):
    return shot.get("fullBody") is True or shot.get("framing","").strip().lower() in WIDE


def sequences(plan, held):
    """Do not mistake a pose id, camera label or new exposure for a new actor."""
    shots = plan["shots"]
    groups, holds, candidates = [], [], []
    for actor, ids in cast(shots).items():
        def add_hold(ns):
            if len(ns) >= 3:
                holds.append(dict(actor=actor, shots=ns, frames=sum(
                    shots[n-1]["end"]-shots[n-1]["frame"] for n in ns)))
        if set(ids) <= held:
            add_hold(ids)
        else:
            for ns in runs(n for n in ids if n in held):
                add_hold(ns)
        links = []
        for a,b in zip(ids, ids[1:]):
            if b != a+1:
                continue
            s,t = shots[a-1],shots[b-1]
            explicit = text(s.get("actionGroup")) and s["actionGroup"] == t.get("actionGroup")
            if explicit or (wide(s) and wide(t)):
                links.append(a)
        for edges in runs(links):
            ns = edges+[edges[-1]+1]
            groups.append(dict(actor=actor, shots=ns))
        for ns in runs(ids):
            if len(ns)>=3:
                candidates.append(ns)
    return groups,holds,candidates


def choose_pilot(plan, direction, groups, holds, candidates):
    """Prefer a connected, dense movement over a manual frame or an isolated effect."""
    shots,fps = plan["shots"],plan["fps"]
    total=shots[-1]["end"]
    length=min(total,max(2,round(4*fps)))
    options=[]
    def offer(ns, kind, weight):
        # Each candidate is bounded by the preview length, even on long dance runs.
        for i,n in enumerate(ns):
            start = shots[n-1]["frame"]
            if i and shots[ns[-1]-1]["end"]-shots[ns[i-1]-1]["frame"] <= length:
                break
            window=[]
            for j in range(i,len(ns)):
                m=ns[j]
                if shots[m-1]["frame"]>=start+length:
                    break
                window.append(m)
            last=min(start+length,shots[window[-1]-1]["end"])
            first=max(0,min(total-length, start-(length-(last-start))//2))
            # Include the two sides of a cut even between two long holds.
            focus=shots[window[len(window)//2]-1]["frame"]
            if len(window)==1 and i+1<len(ns):
                focus=shots[ns[i+1]-1]["frame"]
                first=max(0,min(total-length,focus-length//2))
                window.append(ns[i+1])
            elif len(window)==1:
                focus=(first+first+length)//2
            rows=[shots[m-1] for m in window]
            changes=sum(a.get("poseId")!=b.get("poseId") for a,b in zip(rows,rows[1:]))
            contacts=sum(bool(s.get("contactFrames")) for s in rows)
            score=weight+3*changes+len(window)+4*contacts+sum(bool(s.get("performance")) for s in rows)
            options.append((score,-first,focus,kind,window))
    for g in groups:
        offer(g["shots"],"bodyCuts",12)
    for row in holds:
        for ns in runs(row["shots"]):
            offer(ns,"heldRun",6)
    for ns in candidates:
        offer(ns,"actorRun",2)
    # Also cover important isolated interactions separated by inserts.
    for n,s in enumerate(shots,1):
        if character(s) and s.get("contactFrames") and total>length:
            focus=s["frame"]+s["contactFrames"][0]
            options.append((16,-max(0,min(total-length,focus-length//2)),focus,"contact",[n]))
    # With only one complex acting shot, preserve the existing director's timing
    # within that shot, but do not let a later object take its place.
    for n,s in enumerate(shots,1):
        if total>length and character(s) and s.get("animated") and (
                s.get("pngRig") or s.get("performance") or s.get("motionParts")):
            p=s.get("performance",{})
            events=[c["frame"] for c in s.get("accents",[]) if c.get("via")=="action"]
            keys=[v[0] for v in p.get("keys",[])[1:]]
            offset=(events or keys or [(s["end"]-s["frame"])//2])[0]
            focus=s["frame"]+offset
            options.append((5+min(6,len(s.get("motionParts",[]))),
                            -max(0,min(total-length,focus-length//2)),focus,"actor",[n]))
    if not options:
        return
    _, neg, focus, kind, ns = max(options)
    first=-neg
    end=first+length
    requested=plan.get("pilotFrame")
    if requested is not None and kind=="bodyCuts":
        # Keep a manual choice only if it includes the entire difficult sequence.
        proposed=max(0,min(total-length,requested-length//2))
        if proposed<=shots[ns[0]-1]["frame"] and proposed+length>=shots[ns[-1]-1]["end"]:
            first,end=proposed,proposed+length
    shot=next(i for i,s in enumerate(shots,1) if s["frame"]<=focus<s["end"])
    direction["pilot"]=dict(shot=shot,focus=focus,first=first,end=end,startSeconds=first/fps,
        endSeconds=min(plan["duration"],end/fps),required=True,reason=kind,shots=ns,
        requestedFrame=plan.get("pilotFrame"))


def point(row, size):
    """Screen measurements, never source-sheet proportions. Include support *identity*."""
    w,h=size
    def coords(k,count):
        v=row.get(k)
        require(isinstance(v,list) and len(v)==count and all(map(finite,v))
                and 0<=v[0]<=w and 0<=v[1]<=h and (count==2 or 0<v[2]<=w),
                f"{k} 需成片像素坐标，头部另附宽度")
        return v
    require(isinstance(row,dict) and text(row.get("support")), "标明支撑脚或 air")
    return coords("head",3),coords("foot",2),row["support"]


def compare(before,after,size):
    (x,y,w),(u,v),stance=point(before,size)
    (xx,yy,ww),(uu,vv),next_stance=point(after,size)
    W,H=size
    # Review triggers, not a maximum speed. A real camera cut can be retained on review.
    flags=[]
    if abs(xx-x)>.14*W or abs(yy-y)>.18*H:
        flags.append("headJump")
    if max(w/ww,ww/w)>1.35:
        flags.append("scaleJump")
    if stance==next_stance and stance!="air" and (abs(uu-u)>.08*W or abs(vv-v)>.08*H):
        flags.append("footSlip")
    return dict(headDelta=[round(xx-x,2),round(yy-y,2)],widthRatio=round(ww/w,3),
                footDelta=[round(uu-u,2),round(vv-v,2)],support=[stance,next_stance],flags=flags)


def bound_file(path, hashes):
    data=json.loads(Path(path).read_text(encoding="utf8"))
    require(isinstance(data,dict) and all(data.get(k)==v for k,v in hashes.items()),
            f"{Path(path).name} 未绑定本次文件，请重新核对")
    return data


def assess(plan, report, args, note, trace):
    perf=report["performance"]
    shots=plan["shots"]
    final=bool(args.video)
    groups,holds,candidates=sequences(plan,set(perf["held"]))
    choose_pilot(plan,report["direction"],groups,holds,candidates)
    pilot=report["direction"]["pilot"]
    result=dict(groups=groups,holds=holds,cuts=[],issues=[],pilotRequired=bool(pilot.get("required")))
    report["sequence"]=result
    bound=report["evidence"]["traceBound"]
    from pose_exposure import exposures, style_spans
    result["widePoses"]=exposures(plan,Path(args.plan).resolve().parent,
        trace if bound else None,perf,wide)
    result["styleSpans"]=style_spans(plan)
    from camera_review import review
    review(plan,trace,bound,final,result,note)
    if args.pilot_video:
        from pilot_review import verify
        source=args.audio
        if not final and plan.get("audio"):
            source=Path(args.plan).resolve().parent/plan["audio"]
        result["pilot"]=verify(plan,pilot,args.pilot_video,args.video,source)
        if final and args.audio and not report["screen"]["audio"]["aligned"]:
            result["pilot"]["ok"]=False
            result["pilot"].setdefault("error","成片与短测尚未对齐同一原声")
        if not result["pilot"]["ok"] and not final:
            note("pilotMismatch",pilot.get("shots",[pilot["shot"]]),result["pilot"]["error"])
    if final and result["pilotRequired"] and not result.get("pilot",{}).get("ok"):
        why=result.get("pilot",{}).get("error","缺 --pilot-video")
        result["issues"].append(dict(code="pilotMismatch",shots=pilot["shots"],detail=why))
    hashes={"planSha256":report["direction"]["planSha256"]}
    if final and (args.stage_marks or args.acting_review):
        hashes["videoSha256"]=digest(args.video)
    marks=bound_file(args.stage_marks,hashes).get("shots") if args.stage_marks else {}
    require(isinstance(marks,dict),"stage marks 需 shots 对象")
    decisions=[]
    if args.acting_review:
        require(final and result.get("pilot",{}).get("ok"),"复核决定需本版成片及通过核对的短测")
        hashes["pilotSha256"]=result["pilot"]["sha256"]
        if args.motion:
            hashes["motionSha256"]=digest(args.motion)
        if args.stage_marks:
            hashes["marksSha256"]=digest(args.stage_marks)
        decisions=bound_file(args.acting_review,hashes).get("decisions")
        require(isinstance(decisions,list) and all(isinstance(d,dict) and text(d.get("reason"))
            and text(d.get("observed")) for d in decisions),"decisions 逐项填写 reason 和 observed")
    def flag(code,actor,ns,detail):
        key=dict(code=code,actor=actor,shots=ns)
        accepted=next((d for d in decisions if all(d.get(k)==v for k,v in key.items())),None)
        result["issues"].append(dict(**key,detail=detail,review=accepted))
    actors=cast(shots)
    for row in holds:
        name,ids=row["actor"],row["shots"]
        flag("allHeld",name,ids,f"该角色连续定姿或全片定姿 {row['frames']} 帧。核对整句的动作与停顿")
        # A local pause is still reviewable. A film with zero acting for a
        # recurring character cannot be waived by the exporter's prose alone.
        if ids==actors[name]:
            designs=plan.get("holdDesigns",[])
            require(isinstance(designs,list),"holdDesigns 应为数组")
            if not any(isinstance(d,dict) and d.get("actor")==name and d.get("shots")==ids
                       and all(text(d.get(k)) for k in ("userStillBrief","intent","alternative")) for d in designs):
                result["issues"].append(dict(code="noActorPerformance",actor=name,shots=ids,
                    detail="该角色全片没有局部表演。试做适合的动作并验证入画。仅当用户明确要全程静帧时引用原要求 userStillBrief"))
    for g in groups:
        actor=g["actor"]
        def at(n,edge):
            shot=shots[n-1]
            data=trace.get("shots",{}).get(str(n),{}) if bound else {}
            bucket=data.get("stageMarks",{})
            if isinstance(bucket,dict) and actor not in bucket:
                bucket=marks.get(str(n),{})
            require(isinstance(bucket,dict) and isinstance(bucket.get(actor,{}),dict),"按角色名分组填写 stageMarks")
            return bucket.get(actor,{}).get(edge)
        for a,b in zip(g["shots"],g["shots"][1:]):
            before,after=at(a,"out"),at(b,"in")
            cut=dict(actor=actor,shots=[a,b],frame=shots[b-1]["frame"])
            if before is None or after is None:
                cut["flags"]=["missingMarks"]
                if not final:
                    result["cuts"].append(cut)
                    result.setdefault("marksNeeded",[]).append(dict(actor=actor,shots=[a,b]))
                    continue
                result["issues"].append(dict(code="missingMarks",actor=actor,shots=[a,b],
                    detail="补相邻两帧的头部中心、头宽和脚下支点。不能用原画比例代替成片落点"))
            else:
                cut.update(compare(before,after,(plan["width"],plan["height"])))
                for code in cut["flags"]:
                    flag(code,actor,[a,b],f"第 {cut['frame']} 帧，头位变化 {cut['headDelta']}，头宽倍率 {cut['widthRatio']}，脚位变化 {cut['footDelta']}")
            result["cuts"].append(cut)
    blocked=set()
    for issue in result["issues"]:
        if not issue.get("review"):
            note(issue["code"],issue["shots"],issue["detail"])
            if final or issue["code"]=="noActorPerformance":
                blocked.update(issue["shots"])
            elif issue["code"]=="allHeld":
                designs=plan.get("holdDesigns",[])
                require(isinstance(designs,list),"holdDesigns 应为数组")
                if not any(isinstance(d,dict) and d.get("actor")==issue["actor"] and
                           d.get("shots")==issue["shots"] and text(d.get("intent")) and
                           text(d.get("alternative")) for d in designs):
                    blocked.update(issue["shots"])
    for key in ("blocking","unresolved"):
        perf[key]=sorted(set(perf[key])|blocked)
    return result
