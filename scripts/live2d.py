"""Compile reusable performance cues to Cubism motion3, without changing source models."""
import argparse
import json
import math
import re
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1]/'assets/live2d'
# Natural frequency (rad/s), damping ratio, response. A moving edge may
# follow one wind impulse with a different delay from its neighbouring lock.
WIND = {"ParamHairFront": (19., .71, .78), "ParamHairSide": (13., .58, .96),
        "ParamHairBack": (10., .67, .92), "ParamHem": (7., .79, .76)}
ORAL = re.compile(json.loads(Path(__file__).with_name('face-terms.json').read_text(encoding='utf8'))['driver'], re.I)


def safe_control(name):
    label = re.sub('([a-z])([A-Z])', r'\1 \2', name)
    require(not ORAL.search(label), f'保持原画唇形，移除口部参数 {name}')


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def num(x):
    return type(x) in (int, float) and math.isfinite(x)


def bounds(name):
    if name in ('ParamEyeLOpen', 'ParamEyeROpen'):
        return 0, 1, 1
    if name == 'ParamBreath':
        return 0, 0, 1
    width = 30 if name.startswith('ParamAngle') else 10 if name.startswith('ParamBodyAngle') else 1
    return -width, 0, width


def sample(keys, u):
    if not 0 < u < 1:
        return 0
    for (a, x), (b, y) in zip(keys, keys[1:]):
        if u <= b:
            k = (u-a)/(b-a)
            return x+(y-x)*k*k*(3-2*k)
    return 0


def keyed_action(keys, library, duration, fps):
    """Authored beats in clip frames; use the same sampler as the action library."""
    supported = {name for spec in library.values() for name in spec['tracks']} | set(WIND)
    require(isinstance(keys, dict) and keys, 'parameterKeys 应为参数名到帧点的对象')
    result = {}
    for name, rows in keys.items():
        safe_control(name)
        require(name in supported and isinstance(rows, list) and len(rows) >= 2,
                f'检查 {name} 参数名和逐帧关键点')
        low, neutral, high = bounds(name)
        last = -1
        track = []
        for point in rows:
            require(isinstance(point, list) and len(point) == 2, f'{name} 用 [帧号, 相对默认值的偏移]')
            f, v = point
            require(type(f) is int and last < f <= fps*duration+1e-8 and
                    num(v) and low-neutral <= v <= high-neutral, f'{name} 关键点须递增且在时间与参数范围内')
            track.append([min(1, f/(fps*duration)), v])
            last = f
        require(track[0] == [0,0] and track[-1][1] == 0, f'{name} 从 [0,0] 起，最后回到 0。保持到切点可把复位放在片外')
        if track[-1][0] < 1:
            track.append([1,0])
        result[name] = track
    return dict(duration=duration, tracks=result)


def gaze_keys(targets, fps, duration):
    """Frame is the arrival, not the start. Keep looking there until a new decision or cut."""
    require(isinstance(targets,list) and targets, 'gazeTargets 要有视线落点')
    rows = [[0,0,0]]
    last = math.ceil(duration*fps-1e-8)-1
    for cue in targets:
        require(isinstance(cue,dict) and set(cue)<={'frame','x','y','target','travelFrames'}
                and isinstance(cue.get('target'),str) and cue['target'].strip(), '每个视线落点需写 target')
        hit = cue.get('frame')
        travel = cue.get('travelFrames', max(2,round(.115*fps)))
        x,y = cue.get('x'),cue.get('y')
        require(all(num(v) and abs(v)<=1 for v in (x,y)), '视线 x/y 必须在 [-1,1]')
        require(type(hit) is int and type(travel) is int and travel>=2 and
                rows[-1][0]<=hit-travel and hit<=last, '视线移动至少两帧，禁止重叠或超出片长')
        require([x,y]!=rows[-1][1:], '该落点未改变视线，停留无需加点')
        if hit-travel>rows[-1][0]:
            rows.append([hit-travel,*rows[-1][1:]])
        rows.append([hit,x,y])
    if rows[-1][0]<last:
        rows.append([last,*rows[-1][1:]])
    # Non-integral durations can also end after their last exposed frame.
    # A keyed action accepts frame points, so reset at the exact boundary in normalized time.
    return {key:[[frame/(duration*fps),v[k]] for frame,*v in rows]+[[1,0]]
            for k,key in enumerate(('ParamEyeBallX','ParamEyeBallY'))}


def wind_samples(spec, fps, times):
    """Same cause, separate responses. No oscillator, beat tracker or automatic gust."""
    require(isinstance(spec,dict) and set(spec)=={'keys','tracks'}, 'wind 需要 keys 和 tracks')
    rows,names=spec['keys'],spec['tracks']
    require(isinstance(names,list) and names and all(isinstance(n,str) and n in WIND for n in names)
            and len(set(names))==len(names), 'wind.tracks 只放实际驱动的发束或衣摆，名称需唯一')
    require(isinstance(rows,list) and len(rows)>=2,'wind.keys 至少两个 [帧号, 风力]')
    last=-1
    for row in rows:
        require(isinstance(row,list) and len(row)==2 and type(row[0]) is int
                and last<row[0]<=fps*times[-1]+1e-8 and num(row[1]) and abs(row[1])<=1,
                '风力须在 [-1,1]，帧号在片内递增')
        last=row[0]
    require(rows[0][0]==0,'从第 0 帧的风况开始。可让风穿过切点')
    result={n:[] for n in names}
    state={n:(rows[0][1]*WIND[n][2],0.) for n in names}
    cursor=0
    for j,t in enumerate(times):
        if j:
            span=t-times[j-1]
            steps=max(1,math.ceil(span*240-1e-8))
            dt=span/steps
            for k in range(steps):
                f=(times[j-1]+(k+.5)*dt)*fps
                while cursor+1<len(rows) and f>rows[cursor+1][0]:
                    cursor+=1
                a,wind=rows[cursor]
                if cursor+1<len(rows):
                    b,end=rows[cursor+1]
                    u=(f-a)/(b-a)
                    wind+=(end-wind)*u*u*(3-2*u)
                for name,(x,v) in state.items():
                    omega,zeta,gain=WIND[name]
                    v+=dt*(omega*omega*(gain*wind-x)-2*zeta*omega*v)
                    state[name]=(x+v*dt,v)
        for name in names:
            result[name].append(state[name][0])
    return result


def compile_clip(plan, library, profile=None, physics=()):
    profile = profile or {}
    require(isinstance(profile,dict), '参数映射应为对象')
    for source,target in profile.items():
        if target is not None:
            safe_control(source)
            if isinstance(target,dict) and isinstance(target.get('id'),str):
                safe_control(target['id'])
    fps = plan.get('fps', 30)
    duration = plan.get('duration')
    require(type(fps) is int and 1 <= fps <= 240 and num(duration) and 0 < duration <= 3600, '检查 fps 和 duration')
    events = plan.get('events', [])
    require(isinstance(events, list) and (events or 'parameterKeys' in plan or 'gazeTargets' in plan or 'wind' in plan),
            '需 events、gazeTargets、wind 或 parameterKeys')
    require(not plan.get('lipSync'), '固定唇形，不使用自动对口型')
    if 'parameterKeys' in plan:
        authored = keyed_action(plan['parameterKeys'], library, duration, fps)
        library = {**library, '_authored': authored}
        events = [*events,dict(name='_authored',at=0)]
    if 'gazeTargets' in plan:
        gaze = gaze_keys(plan['gazeTargets'],fps,duration)
        for event in events:
            require(isinstance(event,dict) and isinstance(event.get('name'),str),'检查动作名称')
            require(not set(gaze).intersection(library.get(event['name'],{}).get('tracks',{})),
                    'gazeTargets 单独控制眼球，移除同段叠加的侧看、转头或眼球关键帧')
        library = {**library, '_gaze':dict(duration=duration,tracks=gaze)}
        events = [*events,dict(name='_gaze',at=0)]
    times = [i/fps for i in range(math.ceil(duration*fps-1e-8))]+[duration]
    if 'wind' in plan:
        wind=wind_samples(plan['wind'],fps,times)
        for event in events:
            require(isinstance(event,dict) and isinstance(event.get('name'),str),'检查动作名称')
            require(not set(wind).intersection(library.get(event['name'],{}).get('tracks',{})),
                    '同一通道不能叠加 wind 和手写或预设摆动')
        library={**library,'_wind':dict(duration=duration,tracks=wind)}
        events=[*events,dict(name='_wind',at=0)]
    tracks, owners, skip, clipped = {}, {}, set(), set()
    for event in events:
        require(isinstance(event, dict) and set(event) <= {'name','at','duration','strength','direction'}, '未知动作字段')
        name = event.get('name')
        if isinstance(name,str):
            safe_control(name)
        require(isinstance(name, str) and name in library, f'未知动作 {name}')
        spec = library[name]
        start, length = event.get('at'), event.get('duration', spec['duration'])
        strength, direction = event.get('strength', 1), event.get('direction', 1)
        require(num(start) and num(length) and start >= 0 and length*fps >= 2 and
                start+length <= duration+1e-8, f'{name} 超出时间轴或短于两帧')
        require(num(strength) and 0 <= strength <= 2 and num(direction) and direction in (-1, 1),
                f'{name} 检查 strength 和 direction')
        for key, keys in spec['tracks'].items():
            safe_control(key)
            config = profile.get(key, {})
            if config is None:
                skip.add(key)
                continue
            require(isinstance(config,dict) and set(config) <= {'id','range'}, f'{key} 映射格式错误')
            target = config.get('id', key)
            require(isinstance(target,str) and target.strip(), '缺参数 ID')
            safe_control(target)
            if target in physics:
                skip.add(target)
                continue
            require(owners.setdefault(target,key) == key, f'重复映射 {target}')
            rng = config.get('range',bounds(key))
            require(isinstance(rng,(list,tuple)) and len(rng)==3 and all(map(num,rng))
                    and rng[0] <= rng[1] <= rng[2] and rng[0]<rng[2], f'{target} 需最小值、默认值、最大值')
            side = direction if key.endswith(('X','Z')) or key.startswith('ParamHair') else 1
            if target not in tracks:
                tracks[target] = (rng,[0.0]*len(times))
            values = tracks[target][1]
            for i in range(int(start*fps), min(len(times), math.ceil((start+length)*fps)+1)):
                delta = keys[i] if name=='_wind' else sample(keys, (times[i]-start)/length)*strength*side
                if key in ('ParamEyeLOpen','ParamEyeROpen'):
                    values[i] = min(values[i],delta)
                else:
                    values[i] += delta
    curves = []
    for target, ((lo,base,hi), values) in sorted(tracks.items()):
        low,neutral,high = bounds(owners[target])
        pts = []
        for i,(t,v) in enumerate(zip(times,values)):
            if v < low-neutral-1e-8 or v > high-neutral+1e-8:
                clipped.add(target)
            val = base + (v*(hi-base)/(high-neutral) if v>0 else v*(base-lo)/(neutral-low) if v<0 else 0)
            point = (round(t,8),round(min(hi,max(lo,val)),7))
            if len(pts)>=2 and pts[-2][1]==pts[-1][1]==point[1]:
                pts.pop()
            pts.append(point)
        segments = list(pts[0])
        for t,v in pts[1:]:
            segments.extend([0,t,v])
        curves.append(dict(Target='Parameter',Id=target,Segments=segments))
    count = sum((len(c['Segments'])-2)//3 for c in curves)
    meta = dict(Duration=duration,Fps=fps,Loop=False,AreBeziersRestricted=True,FadeInTime=0,
                FadeOutTime=0,CurveCount=len(curves),TotalSegmentCount=count,
                TotalPointCount=count+len(curves),UserDataCount=0,TotalUserDataSize=0)
    return dict(Version=3,Meta=meta,Curves=curves,UserData=[]),dict(skipped=sorted(skip),clipped=sorted(clipped))


def inspect_model(path):
    model = read(path)
    root = path.parent.resolve()
    refs = model['FileReferences']
    def local(name):
        file = (root/name).resolve()
        require(file.is_relative_to(root) and file.is_file(), f'模型目录内缺文件 {name}')
        return file
    local(refs['Moc'])
    require(refs.get('Textures'), '缺少纹理')
    for name in refs['Textures']:
        local(name)
    physics = set()
    if refs.get('Physics'):
        for group in read(local(refs['Physics']))['PhysicsSettings']:
            physics.update(out['Destination']['Id'] for out in group['Output'])
    known = None
    if refs.get('DisplayInfo'):
        known = {p['Id'] for p in read(local(refs['DisplayInfo']))['Parameters']}
    return model, physics, known


def build(out, plan=None, model_path=None, profile=None):
    lib = read(ASSETS/'actions.json')
    lip_ids=set()
    if model_path:
        model_path = model_path.resolve()
        model, physics, known = inspect_model(model_path)
        # Disable the model's own lip-sync group only in the new playback
        # wrapper. A custom parameter ID may have no name resembling "Mouth".
        if "Groups" in model:
            groups=model["Groups"]
            lip_ids={k for g in groups if g.get("Name")=="LipSync" for k in g.get("Ids",[])}
            model["Groups"]=[g for g in groups if g.get("Name")!="LipSync"]
        root = model_path.parent
        require(out.resolve().is_relative_to(root), '模型模式请将新输出目录放在模型目录内')
        wrapper = root/(model_path.name.removesuffix('.model3.json')+'.mv.model3.json')
        require(not wrapper.exists(), f'已存在 {wrapper}')
        groups = model['FileReferences'].setdefault('Motions', {})
        require('MVDirector' not in groups, '已有 MVDirector 动作组')
        groups['MVDirector'] = []
    else:
        physics, known = set(), None
    plans = {name:dict(fps=60,duration=spec['duration'],events=[dict(name=name,at=0)]) for name,spec in lib.items()}
    plans['quiet'] = read(ASSETS/'quiet.json')
    if plan is not None:
        plans['performance'] = plan
    files, report = {}, {}
    for name, cue in plans.items():
        clip, info = compile_clip(cue,lib,profile,physics)
        ids = [c['Id'] for c in clip['Curves']]
        require(lip_ids.isdisjoint(ids), '参数映射占用了模型的 LipSync 嘴部参数')
        info.update(ids=ids,unconfirmed=sorted(set(ids)-known) if known is not None else None,
                    duration=cue['duration'],index=None)
        report[name] = info
        if not ids:
            continue
        filename = name+'.motion3.json'
        files[filename] = clip
        if model_path:
            info['index'] = len(groups['MVDirector'])
            groups['MVDirector'].append(dict(File=(out.resolve()/filename).relative_to(root).as_posix(),
                                             FadeInTime=0,FadeOutTime=0))
    require(files,'没有可导出的轨道')
    out.mkdir(parents=True,exist_ok=False)
    for filename,obj in files.items():
        (out/filename).write_text(json.dumps(obj,separators=(',',':')),encoding='utf-8')
    (out/'manifest.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    if model_path:
        with wrapper.open('x',encoding='utf-8') as fp:
            json.dump(model,fp,ensure_ascii=False,indent=2)
    return report


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--plan',type=Path)
    parser.add_argument('--model',type=Path)
    parser.add_argument('--profile',type=Path)
    args=parser.parse_args()
    try:
        report=build(args.out,read(args.plan) if args.plan else None,args.model,
                     read(args.profile) if args.profile else None)
        for name,info in report.items():
            print(name,info['duration'], 's', len(info['ids']), 'tracks',info['skipped'],info['clipped'])
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:
        parser.error(str(exc))
