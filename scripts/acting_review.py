"""Evaluate rendered local channels and discrete drawings separately from scene motion."""
import math
import re
from direction import require, text, finite

# Fallback for legacy plans with no declared primary controls. These are only
# review hints, never a substitute for naming the lead in an arbitrary language.
GESTURES = [
    (r"睁眼|合眼|眨眼|闭眼|抬眼|追视|\bblink\b", r"眼|睑|瞳|目|眸|视线|eye|lid|iris|pupil|gaze|look"),
    (r"松手|伸手|挥手|握拳|展臂|展开双臂|\breach\b", r"手|指|腕|掌|臂|肘|拳|肩|arm|wrist|hand|finger|elbow|fist"),
    (r"回头|抬头|低头|转头|\bnod\b", r"头|颈|肩|脸|head|neck|face"),
]


def lead_hint(shot, parts, warn):
    if not shot.get("animated") or not parts:
        return
    # A second gesture can accompany the lead, e.g. a blink during a hand action.
    available=[*parts,*shot.get("motionParts",[])]
    for action, candidates in GESTURES:
        if re.search(action, shot.get("action", ""), re.I) and not re.search(candidates, " ".join(available), re.I):
            warn("leadMismatch", "动作与记录部位可能不符，核对主动作或将已完成的姿势标为定格")


# Review prompts only. A cut into a held pose, a sheltered actor, or a
# deliberately still graphic can all be valid even in a moving environment.
WIND = re.compile(r"风吹|风中|迎风|海风|阵风|逆风|随风|起风|风里|风掠|风拂|风卷|气流|"
                  r"(?:发梢|发丝|长发|衣摆|旗帜|窗帘|树梢|花瓣).{0,5}(?:飘动|扬起|飞扬|翻飞)|"
                  r"\b(?:wind|windy|gusts?|breeze|windblown|windswept)\b", re.I)
FLEX = re.compile(r"发梢|发束|头发|刘海|长发|发丝|马尾|围巾|衣摆|裙摆|丝带|飘带|\bhem|"
                  r"(?<!c)hair|strand|bangs?|ponytail|ribbon|scarf|cloth|skirt|coat|(?<!s)cape", re.I)
GAZE = re.compile(r"追视|抬眼|移开视线|转动眼珠|目光.{0,5}(?:移动|转向|追随)|视线.{0,5}(?:转向|追随|上移)|"
                  r"\b(?:eyes? (?:follow|track)|looks? up|shifts? (?:her |his )?gaze)\b", re.I)


def response_hints(shot, parts, warn):
    for field in ("layerBrief", "responseReason"):
        if field in shot:
            require(text(shot[field]), f"{field} 应为非空文字")
    action = shot.get("action", "")
    channels = " ".join(parts)
    if shot.get("animated") and GAZE.search(action):
        # Lid closure on its own cannot establish a change in gaze.
        if not re.search(r"瞳|眼球|眼珠|视线|目光|虹膜|iris|pupil|gaze|eyeball|look", channels, re.I):
            poses = " ".join(shot.get("keyPoses", []))
            if not re.search(r"抬眼|追视|望向|看向|转眼|视线|目光|瞳|gaze|look", poses, re.I):
                warn("gazePlan", "分镜有视线变化，未见对应部位或换画目标。眨眼不能证明追视，核对起止眼线或改写切入姿势")
    desc = " ".join(str(shot.get(k) or "") for k in ("scene", "action", "sceneAction", "artBrief", "layerBrief"))
    actor = shot.get("characterIds") or re.search(r"人物|少女|少年|人像|背影|侧脸|她|他|角色|\b(?:actor|character)\b", desc, re.I)
    flexible = [part for part in parts if FLEX.search(part)]
    if actor and WIND.search(desc) and not (flexible or shot.get("responseReason")):
        warn("windResponse", "画面有风。核对人物是否受风、哪些发束或衣物可见。试做局部跟随，或用 responseReason 说明为何保持静止")
    perf = shot.get("performance", {})
    drawn = perf.get("mode") in ("cel", "snap") and set(flexible) <= set(perf["lead"])
    layers = shot.get("layers")
    ids = {l["id"] for l in layers if isinstance(l,dict) and text(l.get("id"))} if isinstance(layers,list) else set()
    if flexible and not (shot.get("layerBrief") or set(flexible) <= ids or drawn):
        warn("layerPlan", "有柔性部位，核对独立层、补底和保护区。出图前用 layerBrief 写清轮廓与遮挡，已有绑定则检查权重")


def span(values):
    return max(values)-min(values)


def review_parts(data, shot, tracks, length, warn):
    perf = shot.get("performance", {})
    lead = perf.get("lead", shot.get("motionParts", []))
    mode = perf.get("mode")
    poses = data.get("cels", {})
    require(isinstance(poses, dict), "cels 应按部位提供实际显示的逐帧原画标识")
    for name, ids in poses.items():
        require(isinstance(ids, list) and len(ids) == length and all(v is None or text(v) for v in ids),
                f"{name} 的 cels 需 {length} 帧素材标识，未显示用 null")
    for name in lead:
        ids = poses.get(name, [])
        drawings = len(set(filter(None,ids)))
        if mode in ("cel","snap"):
            if not ids:
                warn("missingCels", f"{name} 未提供实际曝光表，姿势切换未核验")
            else:
                planned = [ids[f] for f, _ in perf["keys"]]
                if None in planned or len(set(planned)) < (3 if mode == "cel" else 2):
                    warn("poseCoverage", f"{name} 关键帧实际可见的不同原画不足，检查遮挡、复用和换姿")
                if any(a == b and ka[1] != kb[1] for a,b,ka,kb in
                       zip(planned,planned[1:],perf["keys"],perf["keys"][1:])):
                    warn("poseTiming", f"{name} 相邻目标姿势仍为同一原画")
                for (prev,label),(frame,next_label) in zip(perf["keys"],perf["keys"][1:]):
                    if label == next_label or not ids[frame] or ids[prev] == ids[frame]:
                        continue
                    first = frame
                    while first > prev and ids[first-1]==ids[frame]:
                        first -= 1
                    if first < frame-1:
                        warn("earlyExposure", f"{name} 的目标原画已在镜内第 {first} 帧出现，计划第 {frame} 帧。核对到达和停留")
        if name not in tracks or (mode != "rig" and drawings > 1):
            continue
        track = tracks[name]
        x, y, _ = zip(*track)
        # Ignore a wrap at 360°. Rotation is a separate signal, not pixels.
        angle = max(abs(math.remainder(k-track[0][2],360)) for _,_,k in track)
        distance = math.hypot(span(x),span(y))
        minimum = perf.get("minTravelPx", 1)
        require(finite(minimum) and minimum >= 0, "minTravelPx 需非负")
        if (angle or distance) and distance < minimum and angle < .5:
            warn("microMotion", f"{name} 局部跨度仅 {distance:.3g}px / {angle:.3g}°，核对投影后可见性")
        if mode == "rig" and length > 2:
            for values, threshold in (([math.dist(a[:2],b[:2]) for a,b in zip(track,track[1:])], minimum),
                                      ([abs(math.remainder(a[2]-b[2],360)) for a,b in zip(track,track[1:])], .5)):
                if sum(values) > threshold and max(values) > .85*sum(values):
                    warn("jointJump", f"{name} 超过 85% 行程集中在相邻两帧，核对蓄力、过渡或跳姿意图")
                    break


def review_space(shot, data, warn):
    planes = data.get("planes", {})
    length = shot["end"]-shot["frame"]
    require(isinstance(planes, dict), "planes 应提供各环境层的投影轨迹")
    if not planes and shot.get("sceneMode") != "2.5d":
        return
    visible = []
    for name, track in planes.items():
        require(isinstance(track, list) and len(track) == length and all(isinstance(k, list)
                and len(k) == 5 and all(map(finite,k)) and k[2] > 0 and 0 <= k[4] <= 1 for k in track),
                f"{name} 需 {length} 个 [x,y,scale,degrees,opacity]")
        if any(k[4] > .01 for k in track):
            visible.append(track)
    if shot.get("sceneMode") != "2.5d":
        return
    if len(visible) < 2:
        warn("missingPlanes", "缺至少两条可见环境层轨迹，无法证明视差")
        return
    # Compare in the first layer's axes. A shared global zoom, pan or roll
    # preserves relative transforms even if layer origins are far apart.
    for j,a in enumerate(visible):
        for b in visible[j+1:]:
            relative = []
            for u,v in zip(a,b):
                if min(u[4],v[4]) <= .01:
                    continue
                delta = complex(v[0]-u[0],v[1]-u[1])/u[2]
                r = math.radians(-u[3])
                q = delta * complex(math.cos(r), math.sin(r))
                relative.append((q.real,q.imag,v[2]/u[2],v[3]-u[3]))
            if len(relative) > 1:
                x,y,s,r = zip(*relative)
                if math.hypot(span(x),span(y)) >= 1 or span(s) >= .002 or span(r) >= .1:
                    return
    warn("flatPlanes", "可见环境层未测得相对运动，请检查图层、遮挡或改用 2D / 静止说明")


def observed_beats(data, shot, index, warn):
    """Compare authored music hits with local motion, independent of camera/ink."""
    perf = shot.get("performance")
    if not perf:
        return []
    tracks, cels = data.get("parts",{}), data.get("cels",{})
    signals = {}
    for name in perf["lead"]:
        ids = cels.get(name)
        if perf["mode"] == "rig":
            values = tracks.get(name)
            if values:
                signals[name] = [f for f,(a,b) in enumerate(zip(values,values[1:]),1)
                        if (math.dist(a[:2],b[:2])>.001 or abs(math.remainder(a[2]-b[2],360))>.001)
                        and (not ids or ids[f] is not None)]
        elif ids:
            signals[name] = [f for f,(a,b) in enumerate(zip(ids,ids[1:]),1) if b and a!=b]
    out = []
    for cue in shot.get("accents",[]):
        if cue["via"] != "action" or (not cue["frame"] and "peak" not in cue):
            continue
        f = cue["frame"]
        peak=cue.get("peak")
        if peak is not None:
            require(isinstance(peak,dict) and text(peak.get("part")) and peak["part"] in perf["lead"] and
                    type(peak.get("radius")) is int and peak["radius"]>0 and
                    peak.get("measure") in ("minX","maxX","minY","maxY","speed"), "peak 参数无效")
            part, measure = peak["part"],peak["measure"]
            tr = tracks.get(part,[])
            first=max(0,f-peak["radius"])
            end=min(len(tr),f+peak["radius"]+1)
            ids=cels.get(part)
            visible=lambda t: not ids or ids[t] is not None
            if measure=="speed":
                values={t:math.dist(tr[t][:2],tr[t-1][:2]) for t in range(max(1,first),end) if visible(t) and visible(t-1)}
            else:
                sign=-1 if measure.startswith("min") else 1
                axis=int(measure.endswith("Y"))
                values={t:sign*tr[t][axis] for t in range(first,end) if visible(t)}
            found = None
            if len(values)>=2 and span(list(values.values()))>.001:
                best=max(values.values())
                found=min((t for t,v in values.items() if v>=best-.001),key=lambda t:abs(t-f))
            if found is None:
                warn("missingPeak",f"镜内第 {f} 帧 {part} 缺可比较的 {measure} 变化")
            elif abs(found-f)>1:
                warn("peakTiming",f"{part} 在核对范围内的 {measure} 出现在镜内第 {found} 帧，距计划 {found-f:+} 帧")
            out.append(dict(shot=index,frame=shot["frame"]+f,musicId=cue.get("musicId"),mode=perf["mode"],
                            peak=measure,part=part,observedFrame=None if found is None else shot["frame"]+found,
                            distanceFrames=None if found is None else abs(found-f)))
            continue
        distance = min((abs(t-f) for times in signals.values() for t in times),default=None)
        # Keep ties. A group of lead channels can move at different times.
        nearest = {k:[shot["frame"]+t for t in times if abs(t-f)==distance] for k,times in signals.items()}
        out.append(dict(shot=index, frame=shot["frame"]+f, musicId=cue.get("musicId"),
                        mode=perf["mode"], nearest={k:v for k,v in nearest.items() if v},
                        distanceFrames=distance))
        if len(signals)==len(perf["lead"]) and (distance is None or distance>1):
            warn("beatWithoutLead",f"镜内第 {f} 帧附近主部位无局部变化。核实到达时机，已停稳可用 hold")
    return out

