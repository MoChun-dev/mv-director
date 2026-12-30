"""Planning hints and checks on evaluated motion. No pose estimation from pixels."""
import json
import math
from pathlib import Path
import re

from review_common import number
from performance_audit import character
from acting_review import lead_hint, response_hints, review_parts, review_space, observed_beats

ACTION = re.compile(r"眨眼|眼睑|追视|转头|回头|抬头|低头|伸手|松手|屈指|指尖|手指|衣摆扬起|衣摆飘动|"
                    r"发梢|发丝|飘发|双马尾|触水|点水|鞋尖|脚尖|踢|迈步|落脚|"
                    r"\b(blink|kick|tiptoe|reach|step|turns? (?:her|his|the) head)\b", re.I)
PERSON = re.compile(r"人物|角色|少女|少年|背影|脸部|人像|眼睛|人脸|双脚|面部|肖像")
FIXED = {"fixed", "static", "固定", "固定机位", "静止", "hold"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def vector(v, n):
    return isinstance(v, list) and len(v) == n and all(number(x) for x in v)


def relative(a, b):
    """Express b in a's local axes to remove common translation and rotation."""
    x, y = b[0]-a[0], b[1]-a[1]
    r = math.radians(a[2])
    return (x*math.cos(r)+y*math.sin(r), y*math.cos(r)-x*math.sin(r),
            math.remainder(b[2]-a[2], 360))


def moving(track):
    x, y, a = track[0]
    return any(math.hypot(i-x, j-y) > 1e-4 or abs(math.remainder(k-a, 360)) > 1e-4
               for i, j, k in track[1:])


def repeating(track):
    """Three or more exact cycles across the shot, including a partial last cycle."""
    prefix = [0]*len(track)
    for i in range(1, len(track)):
        j = prefix[i-1]
        while j and track[i] != track[j]:
            j = prefix[j-1]
        prefix[i] = j + int(track[i] == track[j])
    period = len(track)-prefix[-1]
    return period if period > 1 and len(track) >= 3*period else None


def check_tracks(data, shot, parts, frames, warn):
    length = shot['end']-shot['frame']
    actor, camera = data.get('actorScale'), data.get('cameraScale')
    for name, values in (('actorScale', actor), ('cameraScale', camera)):
        if values is not None:
            count = len(values) if isinstance(values, list) else '非数组'
            require(vector(values, length) and min(values) > 0,
                    f'{name} 需 {length} 帧正数，收到 {count}')
    if actor is None or camera is None:
        warn('missingScale', '人物或机位缩放曲线缺失，比例未核验')
    else:
        ratio = [x/y for x, y in zip(actor, camera)]
        if max(ratio)/min(ratio) > 1.01 and not shot.get('depthReason', '').strip():
            warn('actorScale', f'扣除机位后人物最大与最小比例相差 {max(ratio)/min(ratio)-1:.1%}，核对纵深依据')
        if max(camera)/min(camera) > 1.01 and shot.get('camera', '').lower().strip() in FIXED:
            warn('fixedCamera', '固定镜头出现机位缩放，核对实际运镜')

    tracks = data.get('parts', {})
    require(isinstance(tracks, dict), 'parts 应为部位名到曲线的对象')
    for name, track in tracks.items():
        require(isinstance(track, list) and len(track) == length and all(vector(v, 3) for v in track),
                f'{name} 需 {length} 帧，每帧提供 [x,y,角度]')
    review_parts(data, shot, tracks, length, warn)
    def discrete(name):
        p = shot.get("performance", {})
        return (not (p.get("mode") == "rig" and name in p["lead"])
                and len(set(filter(None, data.get("cels", {}).get(name, [])))) > 1)
    for name in parts:
        if discrete(name):
            continue
        if name not in tracks:
            warn('missingPart', f'缺少 {name} 局部曲线，动作未核验')
        elif not moving(tracks[name]):
            warn('staticPart', f'{name} 无局部变化，复查是否只移动了整张图')
    for name, track in tracks.items():
        if discrete(name):
            continue
        period = repeating(track)
        if period:
            warn('motionLoop', f'{name} 每 {period} 帧精确重复，复查是否需要错开节奏')
    active = list(tracks.values()) if not parts else [tracks[name] for name in parts if name in tracks and not discrete(name)]
    # Synchronous binocular gaze has a fixed interocular distance. The rig
    # separately verifies image changes inside each nonoverlapping eye box.
    meta = data.get("pngRig")
    bound = meta.get("bindings") if isinstance(meta,dict) else None
    eyes = (shot.get("pngRig") and isinstance(bound,dict) and parts and
            all(isinstance(bound.get(k),dict) and bound[k].get("kind")=="eye" for k in parts))
    if not eyes and len(active) > 1 and all(not moving([relative(a, b) for a, b in zip(active[0], other)])
                               for other in active[1:]):
        warn('rigidParts', '各表演部位相对姿势完全固定，检查是否共用整图平移或旋转')

    events = data.get('contacts', [])
    require(isinstance(events, list), 'contacts 应为数组')
    seen = set()
    for event in events:
        require(isinstance(event, dict), '接触记录应为对象')
        f, point, surface = event.get('frame'), event.get('point'), event.get('surfaceY')
        require(type(f) is int and 0 <= f < length and vector(point, 2) and number(surface),
                '接触记录需提供镜内 frame、point:[x,y]、surfaceY')
        seen.add(f)
        if abs(point[1]-surface) > 2:
            warn('contactGap', f'第 {f} 帧接触点与表面相差 {abs(point[1]-surface):.1f} px')
        if 'reaction' in event:
            r = event['reaction']
            require(vector(r, 3) and type(r[0]) is int and 0 <= r[0] < length,
                    'reaction 需为 [镜内起始帧,x,y]')
            if r[0] != f or math.dist(point, r[1:]) > 2:
                warn('reaction', f'第 {f} 帧接触与反馈起始时间或位置不一致，核对延迟和落点')
        elif shot.get('reactionRequired'):
            warn('reaction', f'第 {f} 帧未提供反馈起点')
    if set(frames)-seen:
        warn('missingContact', f'缺接触记录，镜内帧 {sorted(set(frames)-seen)}')


def cut_matches(plan,traces,measured,note):
    """Compare projected pivots at the adjacent decoded frame numbers, only on requested matches."""
    shots=plan["shots"]
    rows=[]
    for i,s in enumerate(shots,1):
        if "matchOut" not in s:
            continue
        ids=s["matchOut"]
        if isinstance(ids,str):
            ids=[ids]
        w,h=plan.get("width"),plan.get("height")
        require(isinstance(ids,list) and ids and all(isinstance(v,str) and v.strip() for v in ids)
                and len(set(ids))==len(ids) and i<len(shots) and number(w) and number(h) and min(w,h)>0,
                f"镜头 {i} matchOut 需主体名、画幅与下一镜")
        if not measured:
            continue
        for name in ids:
            ends=[]
            for j,at in [(i,-1),(i+1,0)]:
                data=traces.get(str(j),{})
                require(isinstance(data,dict) and isinstance(data.get("subjects",{}),dict),"subjects 需逐帧画幅坐标")
                track=data.get("subjects",{}).get(name)
                if track is None:
                    break
                require(isinstance(track,list) and len(track)==shots[j-1]["end"]-shots[j-1]["frame"]
                        and all(vector(v,3) and 0<=v[2]<=1 for v in track),
                        f"镜头 {j} 主体 {name} 需逐帧 [x,y,可见度]")
                ends.append(track[at])
            jump=None
            if len(ends)!=2 or any(a<.05 or not 0<=x<w or not 0<=y<h for x,y,a in ends):
                note("lostMatch",[i,i+1],f"第 {s['end']} 帧切点的 {name} 缺可见支点，请核对过镜帧")
            else:
                jump=math.dist(ends[0][:2],ends[1][:2])/math.hypot(w,h)
                if jump>.18:
                    note("matchGap",[i,i+1],f"第 {s['end']} 帧切点的 {name} 跨越画幅对角线 {jump:.1%}，检查视线衔接")
            rows.append(dict(shot=i,subject=name,cut=s["end"],points=ends,diagonalFraction=jump))
    return rows


def motion_notes(plan, path, note, creative=False):
    shots = plan['shots']
    traces = {}
    if path:
        raw = json.loads(Path(path).read_text(encoding='utf-8'))
        require(isinstance(raw, dict) and number(raw.get('fps')) and raw['fps'] == plan['fps']
                and isinstance(raw.get('shots'), dict), '动作数据需含匹配的 fps 和 shots 对象')
        traces = raw['shots']
        require(set(traces) <= {str(i+1) for i in range(len(shots))}, '动作数据含无效镜号')
    flagged, beats = [], []
    for n, s in enumerate(shots, 1):
        def warn(code, message):
            note(code, [n], message)

        parts, frames = s.get('motionParts', []), s.get('contactFrames', [])
        require(isinstance(parts, list) and all(isinstance(k, str) and k.strip() for k in parts)
                and len(set(parts)) == len(parts), f'镜头 {n} motionParts 需为不重复的部位名数组')
        require(isinstance(frames, list) and all(type(f) is int and 0 <= f < s['end']-s['frame']
                for f in frames) and frames == sorted(set(frames)), f'镜头 {n} contactFrames 需为镜内递增帧号')
        for key in ('depthReason', 'cameraReason', 'stillReason'):
            require(isinstance(s.get(key, ''), str), f'镜头 {n} {key} 应为文本')
        require(type(s.get('reactionRequired', False)) is bool, f'镜头 {n} reactionRequired 应为布尔值')
        desc = ' '.join(s.get(k, '') for k in ('action', 'role', 'framing', 'sceneAction'))
        data = traces.get(str(n))
        observed = isinstance(data, dict) and (data.get('parts') or data.get('contacts'))
        planned = parts or frames or s.get('keyPoses') or s.get('reactionRequired') or observed
        person = character(s) or s.get('animated') or planned or ACTION.search(desc) or PERSON.search(desc)
        if not s.get('animated') and (planned or (person and not s.get('stillReason', '').strip())):
            warn('unmarkedAction', '疑似人物镜头，核对 animated、表演部位或有意静止的理由')
        if creative:
            response_hints(s, parts, warn)
        if s.get('animated'):
            lead_hint(s, s.get("performance", {}).get("lead", parts), warn)
            if s.get('keyPoses') and len(set(map(str.strip, s['keyPoses']))) < 2:
                warn('poses', '至少列出两个不同的实际姿势')
            if not parts:
                warn('motionParts', '分开记录需要独立动作的部位')
        if not frames and (s.get('reactionRequired') or (s.get('animated') and re.search('触水|点水|落脚|触地', desc))):
            warn('contactFrames', '标出实际接触帧并检查反馈起点')
        if data is not None:
            require(isinstance(data, dict), f"镜头 {n} 动作数据应为对象")
            review_space(s, data, warn)
        elif path and s.get("sceneMode") == "2.5d":
            warn("missingPlanes", "缺环境层投影轨迹，视差未核验")
        if person or (str(n) in traces and (not data or set(data)-{"planes","subjects"})):
            flagged.append(n)
            if s.get('camera', '').strip().lower() not in FIXED and not (
                    s.get('cameraReason', '').strip() or s.get('reveal', '').strip()):
                warn('cameraReason', '交代机位移动揭示什么，或标明固定机位')
            if path and not (s.get('animated') is False and s.get('stillReason','').strip() and not planned):
                if str(n) not in traces:
                    warn('missingMotion', '缺实际曲线，人物动作和缩放未核验')
                else:
                    require(isinstance(data, dict), f'镜头 {n} 动作数据应为对象')
                    try:
                        check_tracks(data, s, parts, frames, warn)
                        beats.extend(observed_beats(data, s, n, warn))
                    except ValueError as e:
                        raise ValueError(f'镜头 {n} {e}') from e
    if path and not traces:
        note('missingMotion', [], '未提供任何镜头的实测数据')
    matches=cut_matches(plan,traces,bool(path),note)
    return dict(matches=matches,reviewShots=flagged, traceShots=sorted(map(int, traces)), observedBeats=beats,
                mode='curves' if path else 'plan')
