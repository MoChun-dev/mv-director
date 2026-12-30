"""Review authored attention changes and rendered PNG gestures across the edit.

All output times are absolute frame numbers. A local hold is a valid choice.
The separate blink_policy pass checks coverage across cuts after screen review.
"""
from collections import defaultdict
from itertools import groupby
from direction import finite, require, text


def cues(shot, n):
    exp=shot.get("expression") or {}
    if "eyeBeats" not in exp:
        return None
    items=exp["eyeBeats"]
    require(isinstance(items,list), f"第 {n} 镜 eyeBeats 用数组，保持原画写 []")
    result={"shift":[],"blink":[]}
    for e in items:
        require(isinstance(e,dict) and e.get("kind") in ("shift","blink") and text(e.get("why")),
                f"第 {n} 镜眼部事件需 kind 与 why，写角色为何在此刻行动")
        f=e.get("frame")
        require(type(f) is int and 0<=f<shot["end"]-shot["frame"],
                f"第 {n} 镜 eyeBeats.frame 用镜内到达帧或合眼帧")
        k=e["kind"]
        if k=="shift":
            require(text(e.get("from")) and text(e.get("to")) and e["from"].strip()!=e["to"].strip(),
                    f"第 {n} 镜移眸需不同的 from 和 to。原画已有落点时保持即可")
        absolute=shot["frame"]+f
        require(absolute not in result[k],f"第 {n} 镜同一动作只记一次，双眼共用事件")
        result[k].append(absolute)
    return {k:sorted(v) for k,v in result.items()}


def runs(flags):
    """Inclusive spans. Hold frames separate movements, paired eyes share one span."""
    start=None
    for f,on in enumerate([*flags,False]):
        if on and start is None:
            start=f
        if not on and start is not None:
            yield start,f-1
            start=None


def observed(cfg, data, length, start, fps):
    """Count changes rather than nonzero offsets. Never infer travel across a cut."""
    show=data.get("pngVisible",[True]*length)
    gaze=data.get("pngGaze") or {}
    lids=data.get("pngLids") or {}
    moving=[False]*length
    curves=[]
    for eye in cfg.get("eyes",[]):
        key=eye["id"]
        lid=None
        if eye.get("param"):
            lid=lids.get(key)
            if not (isinstance(lid,list) and len(lid)==length and all(finite(v) and 0<=v<=1 for v in lid)):
                return None  # Older traces do not prove that an eyelid actually closed.
            curves.append(lid)
        if not eye.get("gaze"):
            continue
        samples=gaze[key]
        for t in range(1,length):
            if not (show[t] and show[t-1]) or (lid and min(lid[t],lid[t-1])<=.1):
                continue
            x,y,p=samples[t-1]
            u,v,q=samples[t]
            if max(p,q)>=2 and max(abs(x-u),abs(y-v))>1e-4:
                moving[t]=True
    shifts=[start+b for _,b in runs(moving)]
    blinks,other=[],[]
    if curves:
        # A wink, sustained closure, half-lid or cut through the lid is not
        # evidence of a complete bilateral blink. One eye may be in profile.
        levels=list(zip(*curves))
        open_at=lambda t: 0<=t<length and show[t] and min(levels[t])>=.9
        for a,b in runs([shown and min(v)<.9 for shown,v in zip(show,levels)]):
            shut=[t for t in range(a,b+1) if max(levels[t])<=.1]
            if not shut:
                other.append(dict(frame=start+a,kind="partial"))
            elif not (open_at(a-1) and open_at(b+1)):
                other.append(dict(frame=start+shut[0],kind="cut"))
            elif len(shut)>.6*fps:
                other.append(dict(frame=start+shut[0],kind="closed"))
            else:
                blinks.append(start+(shut[0]+shut[-1])//2)
    return dict(shift=shifts,blink=blinks,other=other)


def review(plan, configs, verified, note):
    """Use real tracks when available. Keep declarations and measurements distinct."""
    fps=plan.get("fps") or 24
    actors=defaultdict(list)
    rows=[]
    unplanned=[]
    no_actor=[]
    for n,s in enumerate(plan["shots"],1):
        expected=cues(s,n)
        cfg=configs.get(n,{})
        if expected is None and not cfg.get("eyes"):
            continue
        ids=s.get("characterIds",[])
        actor=ids[0] if isinstance(ids,list) and len(ids)==1 and text(ids[0]) else None
        if actor is None and (expected or cfg.get("eyes")):
            no_actor.append(n)
        if expected is None:
            unplanned.append(n)
        elif cfg.get("eyes"):
            turns=any(e.get("gaze") for e in cfg["eyes"])
            lids=any(e.get("param") for e in cfg["eyes"])
            if bool(expected["shift"])!=turns or (expected["blink"] and not lids):
                note("eyeBinding",[n],"移眸与眨眼是两个决定。核对 gaze、眼睑绑定和 eyeBeats 是否一一对应")
        actual=None
        if n in verified:
            actual=observed(cfg,verified[n],s["end"]-s["frame"],s["frame"],fps)
        row=dict(shot=n,actor=actor,plan=expected,measured=actual)
        rows.append(row)
        if actual is not None and expected is not None:
            for kind in ("shift","blink"):
                want,got=expected[kind],actual[kind]
                if len(want)!=len(got) or any(abs(a-b)>max(1,round(fps*.08)) for a,b in zip(want,got)):
                    label="移眸" if kind=="shift" else "眨眼"
                    note("eyeTiming",[n],f"{label}计划帧 {want}，可见动作记录 {got}。复看落点、合眼与遮挡")
        if actual is not None and any(q["kind"]=="cut" for q in actual["other"]):
            note("blinkAtCut",[n],"切镜或遮挡截断合眼，和下一镜连看。不要在切入时重播一次眨眼")
        events=actual if actual is not None else expected
        if events is None:
            continue
        if any(abs(t-u)<=max(1,round(.15*fps)) for t in events["shift"] for u in events["blink"]):
            note("eyeOverlap",[n],"眨眼贴着移眸。确认观众看得到新落点，比较删去其一的版本")
        if actor is not None:
            actors[actor].append((n,events))
    if unplanned:
        note("eyeUnplanned",unplanned,"已绑眼部动作。按角色连看，复核动作缘由。新计划在 expression.eyeBeats 标出必要事件")
    if no_actor:
        note("eyeIdentity",no_actor,"没有唯一的角色标识，已跳过跨镜归并。单人镜头沿用同一 characterIds，多人镜头逐人复看")
    for group in actors.values():
        for on,seq in groupby(group,lambda p:bool(p[1]["shift"] or p[1]["blink"])):
            ids=[n for n,_ in seq]
            if on and len(ids)>=3:
                note("eyesEveryShot",ids,"同一角色连续多镜都有眼部动作。先试保留原画眼神，只留改变理解的动作")
        for k in ("blink","shift"):
            hits=[(n,f) for n,e in group for f in e[k]]
            for (i,a),(j,b) in zip(hits,hits[1:]):
                if i!=j and b-a<fps*(.8 if k=="blink" else .35):
                    note("eyeRestart",[i,j],f"跨镜相邻动作 F{a}、F{b}。核对同一次反应有无因切镜重新触发")
    return dict(shots=rows,unit="absoluteFrame",review="双眼合记。未测量为 null，跨镜最低次数和成片证据见 blinkCoverage")
