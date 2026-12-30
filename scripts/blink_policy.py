"""Budget blinks per actor over readable eye time, never per illustration.

The 5/7 s limits are editorial defaults. Count paired eyes once. Gaze changes,
permanent closure, cut-off or unobserved actions never stand in for blinks.
"""
import math

from blink_proof import perceptible
from direction import require, text, finite
from sequence_review import cast


INTERVAL=5
MAX_GAP=7
HIDDEN=("back","closed","offscreen","occluded","distant")


def windows(view,length,n):
    state=view.get("eyeVisibility","visible")
    require(state in ("visible",*HIDDEN),f"第 {n} 镜 eyeVisibility 不识别")
    count=view.get("visibleEyes",1)
    require(type(count) is int and count in (1,2),f"第 {n} 镜 visibleEyes 应为 1 或 2")
    if state!="visible":
        require(text(view.get("eyeReason")) and "eyeWindows" not in view and "visibleEyes" not in view,
                f"第 {n} 镜看不清眼睛需 eyeReason，部分可见只写 eyeWindows")
        return []
    spans=view.get("eyeWindows",[[0,length]])
    require(isinstance(spans,list) and spans,f"第 {n} 镜 eyeWindows 需非空可见区间")
    last=0
    result=[]
    for pair in spans:
        require(isinstance(pair,list) and len(pair)==2 and all(type(x) is int for x in pair)
                and last<=pair[0]<pair[1]<=length,
                f"第 {n} 镜 eyeWindows 用镜内零基帧 [起点,终点)，按序且不重叠")
        a,last=pair
        if result and result[-1][1]==a:
            result[-1][1]=last
        else:
            result.append([a,last])
    require(result==[[0,length]] or text(view.get("eyeReason")),
            f"第 {n} 镜只统计部分时间时用 eyeReason 说明裁切或遮挡")
    return result


def user_still(plan,actor,ids):
    designs=plan.get("holdDesigns",[])
    require(isinstance(designs,list),"holdDesigns 应为数组")
    return any(isinstance(d,dict) and d.get("actor")==actor and d.get("shots")==ids
               and all(text(d.get(key)) for key in ("userStillBrief","intent","alternative"))
               for d in designs)


def check(plan,report,final,note):
    fps=plan["fps"]
    settings=plan.get("blinkPolicy",{})
    require(isinstance(settings,dict) and set(settings)<={"secondsPerBlink","maxGapSeconds","userBrief"},
            "blinkPolicy 仅支持 secondsPerBlink、maxGapSeconds 和 userBrief")
    interval=settings.get("secondsPerBlink",INTERVAL)
    max_gap=settings.get("maxGapSeconds",MAX_GAP)
    require(finite(interval) and finite(max_gap) and .8<=interval<=max_gap,
            "眨眼间隔应大于等于 0.8 秒，最长空档不能短于间隔")
    if interval>INTERVAL or max_gap>MAX_GAP:
        require(text(settings.get("userBrief")),"仅用户明确指定更少眨眼时，在 blinkPolicy.userBrief 保留其要求")
    perf=report["performance"]
    timing={row["shot"]:row for row in perf["eyeRhythm"]["shots"]}
    decoded={r["shot"]:r.get("face",{})
             for r in report.get("screen",{}).get("heldComparison",[])}
    actors=cast(plan["shots"])
    failures=set()
    summary=[]
    def flag(code,ids,why):
        failures.update(ids)
        note(code,ids,why)

    for actor,ids in actors.items():
        elapsed=0
        planned,verified,seen,skipped,slots,assumed=[],[],[],[],[],[]
        for n in ids:
            shot=plan["shots"][n-1]
            start=shot["frame"]
            exp=shot.get("expression") or {}
            cast_ids=shot.get("characterIds") or ["?"]
            lead=exp.get("eyeActor",cast_ids[0] if len(cast_ids)==1 else None)
            require(lead is None or lead in cast_ids,f"第 {n} 镜 eyeActor 必须出现在 characterIds")
            others=shot.get("eyeViews",{})
            require(isinstance(others,dict) and all(k in cast_ids and k!=lead and isinstance(v,dict)
                    for k,v in others.items()),f"第 {n} 镜 eyeViews 仅标其他在场角色的可见性")
            view=exp if lead==actor else others.get(actor,{})
            require(lead or not any(k in exp for k in ("eyeWindows","eyeVisibility","visibleEyes")),
                    f"第 {n} 镜请标明 eyeActor 或在 eyeViews 中分别记录同框角色的可见性")
            data=timing.get(n,{})
            want=data.get("plan") or {}
            screen=decoded.get(n,{})
            actual=data.get("measured") or screen.get("lidTrack",{})
            if not lead and actor==cast_ids[0] and (want.get("blink") or actual.get("blink")):
                flag("blinkIdentity",[n],"多人同框，在 expression.eyeActor 写这组眼睑所属角色，不能一眨算多人")
            if lead!=actor:
                want,actual={},{}
            spans=windows(view,shot["end"]-start,n)
            live=[(a+start,b+start) for a,b in spans]
            if live:
                seen.append(n)
                if "eyeVisibility" not in view and "eyeWindows" not in view:
                    assumed.append(n)
            else:
                skipped.append(dict(shot=n,reason=view["eyeReason"],state=view["eyeVisibility"]))
            # Project absolute frame numbers into the actor's own compressed
            # clock. Only explicit occlusion or off-screen time stops that clock.
            def clock(frame):
                t=elapsed
                for a,b in live:
                    if a<=frame<b:
                        return t+frame-a
                    t+=b-a
                return None
            def add(seq,f):
                t=clock(f)
                if t is not None:
                    seq.append((t,f,n))
            if any(clock(f) is None for track in (want,actual) for k in ("shift","blink") for f in track.get(k,[])):
                flag("eyeOutside",[n],"眼部事件落在不可见时间，复核取景、eyeWindows 和动作落点")
            for f in want.get("blink",[]):
                if not any(a<f<b-1 for a,b in live):
                    flag("blinkAtBoundary",[n],f"F{f} 前后没有可见的睁眼帧，提前或推迟这次合眼")
                    continue
                add(planned,f)
            if final and lead==actor:
                good=[]
                for event in screen.get("blinkEvents",[]):
                    f=event["frame"]
                    if (f in actual.get("blink",[]) and perceptible(event,fps)
                            and len(event["eyes"])==view.get("visibleEyes",len(event["eyes"]))
                            and any(a<=event["before"]<event["after"]<b for a,b in live)):
                        good.append(f)
                        add(verified,f)
                # One decoded event cannot fulfil two promises.
                available=set(good)
                for f in want.get("blink",[]):
                    near=min(available,key=lambda t:abs(t-f),default=None)
                    if near is None or abs(f-near)>max(1,round(fps*.08)):
                        flag("blinkUnconfirmed",[n],f"F{f} 没有对应的完整可见眨眼。核对睁、合、重开，双眼、留帧、遮挡和同机位冻结对照")
                    else:
                        available.remove(near)
            for a,b in live:
                margin=max(2,math.ceil(.18*fps))
                if b-a>2*margin:
                    slots.append((elapsed+margin,elapsed+b-a-margin-1,n,a+margin))
                elapsed+=b-a
        if assumed and elapsed>=fps*interval:
            note("eyeVisibility",assumed,f"{actor} 未登记眼睛是否可辨，先按全镜可见统计。逐镜确认背影、闭眼、遮挡与插镜")
        brief=user_still(plan,actor,ids) and all(plan["shots"][n-1].get("animated") is False for n in ids)
        minimum=0 if brief else math.floor(elapsed/(fps*interval))
        events=verified if final else planned
        distinct=[]
        for t,f,n in events:
            # Count a close pair once. Separate real reactions can still be kept.
            if not distinct or f-distinct[-1][1]>=.8*fps:
                distinct.append((t,f,n))
        edges=[0,*[t for t,_,_ in distinct],elapsed]
        gaps=sorted(((b-a,a,b) for a,b in zip(edges,edges[1:])),reverse=True)
        longest=gaps[0][0]
        low=len(distinct)<minimum
        late=not brief and longest>fps*max_gap
        if low:
            flag("blinkMinimum",seen,f"{actor} 可辨眼睛 {elapsed/fps:.2f} 秒，至少 {minimum} 次完整眨眼，目前 {len(distinct)} 次。移眸、持续闭眼不计")
        if late:
            flag("blinkGap",seen,f"{actor} 最长 {longest/fps:.2f} 秒可见时间未眨眼。检查段首、镜间和尾段，将一次反应放在较长空档")
        candidates=[]
        if low or late:
            # Show candidate shots only. Do not schedule a metronome or assign
            # an event on every new illustration. The actor's motivation wins.
            for _,a,b in gaps:
                for left,right,n,first in slots:
                    lo=max(left,a+math.ceil(fps*(.8 if a else .4)))
                    hi=min(right,b-math.ceil(fps*(.8 if b<elapsed else .4)))
                    if hi>=lo:
                        candidates.append(dict(shot=n,first=first+lo-left,last=first+hi-left))
                if candidates:
                    break
        summary.append(dict(actor=actor,visibleShots=seen,assumedVisible=assumed,excluded=skipped,visibleFrames=elapsed,
                    visibleSeconds=round(elapsed/fps,3),minimum=minimum,userStill=brief,
                    planned=[f for _,f,_ in planned],confirmed=[f for _,f,_ in verified] if final else None,
                    credited=len(distinct),longestGapSeconds=round(longest/fps,3),candidateWindows=candidates))
    perf["blinkCoverage"]=dict(stage="decoded" if final else "plan",secondsPerBlink=interval,
                                maxGapSeconds=max_gap,actors=summary,blocking=sorted(failures))
    for key in ("unresolved","blocking"):
        perf[key]=sorted(failures.union(perf[key]))

if __name__=="__main__":
    import json
    import sys
    from review_common import timeline
    from eye_rhythm import review

    if len(sys.argv)!=2:
        raise SystemExit("Use blink_policy.py TIMELINE.json")
    try:
        plan=timeline(sys.argv[1])
        notes=[]
        def record(code,ids,why):
            notes.append(dict(code=code,shots=ids,message=why))
        perf=dict(eyeRhythm=review(plan,{},{},record),unresolved=[],blocking=[])
        check(plan,dict(performance=perf),False,record)
        print(json.dumps(dict(**perf["blinkCoverage"],notes=notes),ensure_ascii=False,indent=2))
        raise SystemExit(1 if perf["blocking"] else 0)
    except (OSError,ValueError,TypeError,AttributeError) as exc:
        print(exc,file=sys.stderr)
        raise SystemExit(2)
