"""Resolve character shots and corroborate executed motion without grading acting."""
from pathlib import Path
import json
import math
import re
import subprocess

from direction import check_roi, digest, require, text
import eye_rhythm


def face_choices(shots, rows, note):
    """Share the exact image-queue policy. Include unplanned controls in custom exports."""
    channels = {}
    for n,row in rows.items():
        channels[n] = [name for key in ("parts","cels","parameters") for name in (row.get(key) or {})]
    run = subprocess.run(["node",Path(__file__).with_name("face-policy.cjs")],
        input=json.dumps(dict(shots=shots,channels=channels)), capture_output=True, text=True)
    require(not run.returncode,run.stderr.strip() or "检查人物表演字段")
    result = json.loads(run.stdout)
    affected=set()
    for issue in result["issues"]:
        note(issue["code"],issue["shots"],issue["message"])
        affected.update(issue["shots"])
    return result["states"],sorted(affected)


def motion_permissions(shots, base, rows, final, note, fps=None):
    """Apply the same checks to the plan and the controls a custom renderer actually recorded."""
    inputs = {n:{k:v for k,v in row.items() if not k.startswith("png") or k=="pngIntegrity"} for n,row in rows.items()}
    run = subprocess.run(["node",Path(__file__).with_name("motion-policy.cjs")],
        input=json.dumps(dict(shots=shots,base=str(base.resolve()),rows=inputs,strict=final,fps=fps)),
        capture_output=True, text=True)
    require(not run.returncode,run.stderr.strip() or "检查分层与人物动态权限")
    result=json.loads(run.stdout)
    affected=set()
    for issue in result["issues"]:
        note(issue["code"],issue["shots"],issue["message"])
        affected.update(issue["shots"])
    return result["permissions"],affected


def face_registration(cfg, observed, fail):
    require(isinstance(cfg.get("eyes",[]),list) and all(isinstance(e,dict) and text(e.get("id"))
            and isinstance(e.get("gaze",{}),dict) for e in cfg.get("eyes",[])), "检查 PNG 眼部绑定")
    if "protect" in cfg:
        guards=cfg["protect"]
        require(isinstance(guards,dict) and guards and all(text(name) and isinstance(r,list) and len(r)==4
                and all(type(v) is int and v>=0 for v in r) and min(r[2:])>0 for name,r in guards.items()),
                "protect 按名称标记原画中需保持的 [x,y,w,h]，如 shoulder")
    if "mouthBox" in cfg:
        box=cfg["mouthBox"]
        require(isinstance(box,list) and len(box)==4 and all(type(a) is int and a>=0 for a in box)
                and box[2]>=3 and box[3]>=2, "mouthBox 应在裁片坐标中填写 [x,y,w,h]")
    if cfg.get("eyes") or cfg.get("mouthBox") is not None or observed:
        if not observed:
            fail("unseenMouth","看过每格实际原画后填写 expression.observedMouth。微张算 open，画外或遮挡用 hidden")
        if observed in ("open","closed") and not cfg.get("mouthBox"):
            fail("unlockedMouth","PNG 绑定缺 mouthBox。在裁片上圈住完整唇线和两端嘴角")
        if observed=="hidden" and cfg.get("mouthBox") is not None:
            fail("mouthConflict","原画有 mouthBox，复看可见嘴部状态")
    for eye in cfg.get("eyes",[]):
        gaze=eye.get("gaze")
        if gaze is None and re.search(r"iris|gaze|pupil|eyeball|虹膜|瞳|眼珠|眼球",eye["id"],re.I):
            fail("noIrisMotion",eye["id"]+" 只有眼睑绑定。需要追视时绑定 gaze，只眨眼则按眼睑记录")
        if gaze is not None and not (gaze.get("iris") or gaze.get("disc")):
            fail("unmaskedIris",eye["id"]+" 缺独立虹膜。用 gaze.disc 或 gaze.iris，固定眼白与睫毛")


def check_face_trace(cfg, data, length, visible, fail):
    gazes=[eye for eye in cfg.get("eyes",[]) if eye.get("gaze")]
    record=data.get("pngFace") or {}
    require(isinstance(record,dict) and isinstance(data.get("pngGaze",{}),dict), "检查 pngFace 和 pngGaze 记录")
    matrices=record.get("projection")
    if not (isinstance(matrices,list) and len(matrices)==length and all(
            (m is None and not show) or (isinstance(m,list) and len(m)==6 and
            all(type(v) in (int,float) and math.isfinite(v) for v in m) and abs(m[0]*m[3]-m[1]*m[2])>1e-9)
            for show,m in zip(visible,matrices))):
        fail("unverifiedFace","自编渲染器每帧做完人物局部处理后调用 rig.observe，记录本帧真实投影")
    if cfg.get("mouthBox") and not re.fullmatch("[a-f0-9]{64}",str(record.get("mouthSha256",""))):
        fail("unverifiedMouth","缺嘴部原画校验。完成局部合成后检查 mouthBox")
    if cfg.get("protect"):
        locks=record.get("protectedSha256")
        if not (isinstance(locks,dict) and locks.keys()==cfg["protect"].keys() and
                all(re.fullmatch("[a-f0-9]{64}",str(v)) for v in locks.values())):
            fail("unverifiedProtect","缺保护区校验。局部合成完成后逐帧调用 rig.observe")
    if cfg.get("half"):
        tracks=data.get("pngLids")
        for eye in cfg.get("eyes",[]):
            if not eye.get("param"):
                continue
            values=tracks.get(eye["id"]) if isinstance(tracks,dict) else None
            if not isinstance(values,list) or not all(type(x) in (int,float) and x in (0,.5,1) for x in values):
                fail("unverifiedLids",eye["id"]+" 缺睁、半闭、闭三档实拍曝光记录")
            elif not any(x==.5 and show for x,show in zip(values,visible)):
                fail("unusedHalf",eye["id"]+" 已配半闭稿但成片没有半闭曝光。调整曲线或移除不用的绑定")
    if "pngLids" in data:
        lids=data["pngLids"]
        expected={eye["id"] for eye in cfg.get("eyes",[]) if eye.get("param")}
        if not (isinstance(lids,dict) and set(lids)==expected and all(
                isinstance(v,list) and len(v)==length and all(type(x) in (int,float) and 0<=x<=1 for x in v)
                for v in lids.values())):
            fail("unverifiedLids","眼睑开合记录应逐眼逐帧提供 0 到 1 的实际曝光值")
    for eye in gazes:
        key=eye["id"]
        samples=(data.get("pngGaze") or {}).get(key)
        if not (isinstance(samples,list) and len(samples)==length and all(isinstance(p,list)
                and len(p)==3 and type(p[2]) is int and p[2]>=0 and
                all(type(v) in (int,float) and math.isfinite(v) for v in p[:2]) for p in samples)):
            fail("unverifiedGaze",key+" 缺实际虹膜位移和遮挡后的像素记录")
            continue
        shown=[p for p,show in zip(samples,visible) if show]
        if not any(p[2]>=2 for p in shown) or len({tuple(p[:2]) for p in shown})<2:
            fail("noIrisMotion",key+" 没有可见的独立移眸。核对睁眼时间与目标，删掉不需要的 gaze")


def gaze_pattern(cfg, data):
    """Compare one eye per shot in local axes, independent of image size and face roll."""
    eye=next((e for e in cfg.get("eyes",[]) if e.get("gaze")),None)
    if not eye:
        return None
    g=eye["gaze"]
    rows=data["pngGaze"][eye["id"]]
    require(isinstance(g.get("travel"),list) and len(g["travel"])==2 and
            all(type(v) in (int,float) and math.isfinite(v) for v in [*g["travel"],g.get("roll",0)]),
            "检查 gaze.travel 和 roll")
    turn=math.radians(g.get("roll",0))
    c,s=math.cos(turn),math.sin(turn)
    tx,ty=g["travel"]
    pattern=[]
    for i in range(21):
        x,y,_=rows[round(i*(len(rows)-1)/20)]
        pattern.append((round(10*(c*x+s*y)/tx) if tx else 0,
                        round(10*(c*y-s*x)/ty) if ty else 0))
    return tuple(pattern) if len(set(pattern))>1 else None


def character(shot):
    """Use actual roles and identifiers before fallible language hints."""
    layers = shot.get("layers") or []
    actor = any(isinstance(layer, dict) and layer.get("role") in ("actor", "part")
                for layer in layers) if isinstance(layers, list) else False
    if (actor or shot.get("characterIds") or shot.get("pngRig") or shot.get("motionDriver") == "pngRig"
            or shot.get("subjectType") == "character"):
        return True
    if shot.get("subjectType") in ("object", "environment", "graphic", "text"):
        return False
    return bool(shot.get("poseId", "").strip() or shot.get("expression") or shot.get("performance"))


def png_inputs(file):
    """Read local binding files; the trace alone cannot authenticate its own inputs."""
    cfg = json.loads(file.read_text(encoding="utf-8"))
    require(isinstance(cfg, dict), "PNG 绑定需 JSON 对象")
    sources = {"rigSha256": digest(file)}
    for field, name in [("image","image"),("motion","motion"),("closed","closed"),("matteSource","matte")]:
        item = cfg.get(field)
        if field in ("image","motion") or item is not None:
            require(text(item), "PNG 绑定缺 "+field)
        sources[name+"Sha256"] = digest(file.parent/item) if item else None
    if "half" in cfg:
        require(text(cfg["half"]) and cfg.get("closed"), "半闭眼曝光须与闭眼稿一起登记")
        sources["halfSha256"]=digest(file.parent/cfg["half"])
    parts = {}
    for key, kind in [("eyes", "eye"), ("strands", "strand"), ("hems", "hem")]:
        entries = cfg.get(key, [])
        require(isinstance(entries, list), "PNG 的 "+key+" 必须为数组")
        for part in entries:
            require(isinstance(part, dict) and text(part.get("id")) and part["id"] not in parts,
                    "PNG 部位需要不重复的 id")
            gaze = part.get("gaze", {})
            require(isinstance(gaze, dict), "gaze 需为对象")
            params = [x for x in [part.get("param"),gaze.get("x"),gaze.get("y")] if x is not None]
            require(params and all(map(text,params)), "缺参数 "+part["id"])
            parts[part["id"]] = dict(kind=kind, params=list(dict.fromkeys(params)))
    require(parts, "PNG 未指定眼、独立发束或衣摆边缘")
    return dict(**sources, startFrame=cfg.get("startFrame",0), bindings=parts), cfg.get("frames")


def check_png(shot, base, data, planned, fail, cfg):
    length = shot["end"]-shot["frame"]
    meta, frames = png_inputs(base/shot["pngRig"])
    require(frames is None or frames == length, "PNG frames 与镜长不符")
    if data.get("pngRig") != meta:
        fail("unboundRig", "动作、素材或绑定与导出记录不符。用当前 PNG 和 motion3 重新渲染并记录 --trace")
        return []
    if data.get("pngFrames") != list(range(length)):
        fail("rigTiming", "PNG 逐帧调用记录不完整或乱序")
        return []
    seals=data.get("pngIntegrity")
    if not (isinstance(seals,list) and len(seals)==length and all(
            isinstance(r,list) and len(r)==2 and type(r[0]) is int and r[0]==i
            and isinstance(r[1],str) and re.fullmatch("[a-f0-9]{64}",r[1]) for i,r in enumerate(seals))):
        fail("unsealedActor","缺当前逐帧人物完整性校验。移除整图局部拉伸，重新用 rig.frame 和 rig.observe 导出")
    visible = data.get("pngVisible", [True]*length)
    activity = data.get("pngActivity", {})
    require(isinstance(visible, list) and len(visible)==length and all(type(x) is bool for x in visible)
            and isinstance(activity, dict), "PNG 可见性或像素记录格式错误")
    check_face_trace(cfg, data, length, visible, fail)
    used = []
    for part in meta["bindings"]:
        if part not in planned:
            continue
        values = activity.get(part)
        if not isinstance(values, list) or len(values)!=length or not all(type(x) is int and x>=0 for x in values):
            fail("noLayerPixels", part+" 缺少绘制时的逐帧图层像素记录")
        elif not any(v and n for v,n in zip(visible,values)):
            fail("noLayerPixels", part+" 只有参数变化，未测到有效图层差异。复查遮罩和可见范围")
        else:
            used.append(part)
    if not used:
        fail("unusedRig", "声明了 PNG 绑定却没有可核对的活动部位。将实际部位 id 写入 motionParts")
    return used


def audit(plan, base, trace, bound, final, note, motion_issues):
    """Only missing evidence can block a declared creative final. Opinions stay advisory."""
    held, animated, missing, png = [], [], [], []
    configs, verified, unguarded = {}, {}, []
    patterns={}
    rows = trace.get("shots", {})
    faces, unresolved = face_choices(plan["shots"], rows, note)
    permissions, restricted = motion_permissions(plan["shots"],base,rows,final,note,plan.get("fps"))
    unresolved=sorted(set(unresolved)|restricted)
    for n,s in enumerate(plan["shots"],1):
        if not character(s):
            continue
        def fail(code, message):
            if n not in unresolved:
                unresolved.append(n)
            note(code,[n],message)
        exp = s.get("expression")
        if exp is not None:
            require(isinstance(exp,dict) and text(exp.get("visible")) and
                    all(text(exp[k]) for k in ("intent","reason") if k in exp),
                    f"镜头 {n} expression 用 visible 描述画面，intent 可写角色用意")
            if "roi" in exp:
                check_roi(exp["roi"],plan)
        if "pngRig" in s:
            require(text(s["pngRig"]),f"镜头 {n} pngRig 需绑定文件路径")
        observed=(exp or {}).get("observedMouth")
        cfg=None
        if s.get("pngRig") and (base/s["pngRig"]).is_file():
            cfg=json.loads((base/s["pngRig"]).read_text(encoding="utf-8"))
            require(isinstance(cfg,dict), "PNG 绑定需 JSON 对象")
            face_registration(cfg,observed,fail)
            configs[n]=cfg
            if not cfg.get("protect") and not cfg.get("strands") and any(
                    re.search(r"发梢|发束|头发|刘海|马尾|(?<!c)hair|ponytail|bangs",part,re.I)
                    for part in s.get("motionParts",[])):
                unguarded.append(n)
            if (exp or {}).get("eyeBeats")==[] and cfg.get("eyes"):
                fail("eyeHoldConflict","已决定保留原画眼神。本镜移除眼部绑定，若确有表演则写下触发和落点")
            if not any(e.get("gaze") for e in cfg.get("eyes",[])) and any(
                    re.search(r"iris|gaze|pupil|eyeball|视线|虹膜|眼珠|眼球|瞳孔",name,re.I)
                    for name in s.get("motionParts",[])):
                fail("noIrisMotion","已承诺追视，但 PNG 没有虹膜绑定。检查 gaze 与双眼目标")
        elif final and exp and (s.get("image") or s.get("layers")) and not observed:
            fail("unseenMouth","按实图填写 expression.observedMouth，遮挡或未入画用 hidden")
        if not exp and (s.get("pngRig") or re.search(r"脸|表情|特写|近景|close.?up",s.get("framing",""),re.I)):
            note("actingChoice",[n],"先看原画。核对目光落点、嘴型和手势。用 expression.visible 指明此刻看得见的选择")
        desc = " ".join((s.get("action",""),(exp or {}).get("visible",""),str(s.get("artBrief",""))))
        if re.search(r"哭喊|嚎啕|痛哭|泪流|流泪|尖叫|呐喊|嘶吼|大叫|张大嘴|\b(?:scream\w*|sobbing|crying)\b",desc,re.I
                     ) and not (exp or {}).get("reason"):
            note("actingAlternative",[n],"大表情可能抢先交代结局。对看一个由身体或画面承担强度的方案。有剧情或用户依据可记 expression.reason")
        parts = s.get("motionParts",[])
        if s.get("animated") is False and text(s.get("stillReason")) and not (
                parts or s.get("performance") or s.get("pngRig") or s.get("contactFrames")):
            held.append(n)
            continue
        if not s.get("animated") or not parts:
            missing.append(n)
            fail("unresolvedActing","确定表演部位并渲染，或明确 animated:false 和 stillReason。道具姿势可用 subjectType:object")
            continue
        animated.append(n)
        # An image drawn once has no local transform. A change of exposure,
        # existing model or actual part rig can also carry the performance.
        flat = s.get("image","").lower().endswith(".png") and not s.get("layers")
        alternate = (s.get("performance",{}).get("mode") in ("cel","snap")
                     or s.get("motionDriver") in ("model","layers"))
        if not s.get("pngRig") and (s.get("motionDriver")=="pngRig" or (flat and not alternate)):
            fail("unboundRig","人物只有单张 PNG。先用 live2d.py 和 png-rig.cjs 绑定，再把 image 换成 pngRig。已有模型或分层需记录实测")
        if not final and not trace:
            continue
        data = rows.get(str(n))
        if not data or (final and not bound):
            fail("unverifiedActing","缺本版人物逐帧记录。导出时加 --trace，审片时传 --motion，绑定时间表和视频")
            continue
        if not set(parts) <= set(data.get("parts", {}))|set(data.get("cels", {})):
            fail("untrackedActing","缺少承诺的部位轨迹或换画")
        if s.get("pngRig"):
            if (exp or {}).get("eyeBeats") and any(e.get("param") for e in cfg.get("eyes",[])) and "pngLids" not in data:
                fail("unverifiedLids","本镜有眼睑表演。请重新导出实际开合记录 pngLids")
            used = check_png(s,base,data,parts,fail,cfg)
            if used and n not in unresolved:
                verified[n]=data
                pattern=gaze_pattern(cfg,data)
                if pattern:
                    patterns.setdefault(pattern,[]).append(n)
            if used:
                png.append(dict(shot=n,parts=used,visibility="bounds" if "pngVisible" in data else "unverified"))
        elif data.get("pngRig"):
            fail("unboundRig","时间表缺实际用过的 pngRig 路径")
        if n in motion_issues:
            fail("actingMismatch","实测主动作缺失或部位共用刚性变换，核对前面的部位诊断")
    for ids in patterns.values():
        if len(ids)>=3:
            note("repeatedGaze",ids,"多镜视线方向和时机近乎相同。看每镜的注视对象，只有刻意呼应才保留重复")
    rhythm=eye_rhythm.review(plan,configs,verified,note)
    # Check the declared exposure here. Cross-cut coverage and per-event
    # proof require the decoded passes and are checked after this audit.
    for row in rhythm["shots"]:
        n=row["shot"]
        wanted=(row["plan"] or {}).get("blink",[])
        if not (final and n in configs and wanted and row["measured"] is not None):
            continue
        actual=row["measured"]["blink"]
        if len(actual)<len(wanted):
            note("missingBlink",[n],"计划中的完整眨眼未出现。检查开合、遮挡和切点；有意长闭眼需重记表演")
            if n not in unresolved:
                unresolved.append(n)
    if unguarded:
        note("hairIsolation",unguarded,"发束由外部处理，未标保护区。逐帧只关头发，确认肩线、衣领、脸和发根重合。靠肩时补 protect.shoulder")
    unresolved.sort()
    return dict(animated=animated, held=held, missing=missing, png=png, faces=faces, unresolved=unresolved,
                eyeRhythm=rhythm, permissions=permissions,
                blocking=unresolved if final else [], review="复看原画和成片。像素活动无法判断情绪、遮挡或美感")


def expression_sheet(plan, video, trace, ids, out):
    """Choose actual displayed exposures. An ink peak is not an emotion classifier."""
    from review_common import decoded, mosaic
    samples = []
    for number in ids:
        s = plan["shots"][number-1]
        start, stop = s["frame"], s["end"]
        length = stop-start
        data = trace.get("shots",{}).get(str(number),{})
        # Sample after the cut and before the outgoing flash. Prefer a lid
        # or gaze change over a large movement of many pixels of hair.
        first = min(stop-1,start+min(round(plan["fps"]*.18),length//5))
        last = max(first,stop-1-min(round(plan["fps"]*.1),length//5))
        focus = (first+last)//2
        activity = data.get("pngActivity",{})
        bindings = (data.get("pngRig") or {}).get("bindings",{})
        if isinstance(bindings,dict) and isinstance(activity,dict):
            eyes = [activity[k] for k,v in bindings.items() if isinstance(v,dict) and v.get("kind")=="eye"
                    and isinstance(activity.get(k),list) and len(activity[k])==length and
                    all(type(x) is int for x in activity[k])]
            if eyes:
                gain=[sum(parts) for parts in zip(*eyes)]
                if max(gain)>min(gain):
                    focus=start+max(range(length),key=lambda i:(gain[i],-abs(start+i-focus)))
                    first=min(first,focus)
                    last=max(last,focus)
        roi = (s.get("expression") or {}).get("roi",s.get("keepClear"))
        if roi is not None:
            check_roi(roi,plan)
        samples.append(dict(shot=number,frames=[first,focus,last],roi=roi))
    require(samples,"计划里没有可供核对的人物镜头")
    if len(samples)>25:
        samples=[samples[round(j*(len(samples)-1)/24)] for j in range(25)]
    indices=sorted({f for row in samples for f in row["frames"]})
    with decoded(video,indices) as files:
        paths = dict(zip(indices,files))
        grid=[]
        for row in samples:
            label=f"S{row['shot']:02}"
            f=row["frames"][1]
            grid.append((paths[f],None,f"{label}    Frame {f}"))
            for f in row["frames"]:
                grid.append((paths[f],row["roi"],f"{label}    F{f:04}    {f/plan['fps']:.3f}s"))
        mosaic(grid,out,4)
    return dict(samples=samples,subset=len(ids)>len(samples))
