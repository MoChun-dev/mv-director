"""Sample the actual export, distinguish motion hints from human interpretation."""
from contextlib import contextmanager, ExitStack
import json
import math
from pathlib import Path
import subprocess

import numpy as np

from direction import require, check_roi
from review_common import check_rate, decoded, mosaic
from mv import RATE, check_audio, pcm, probe


def presented_audio(video, duration):
    """Keep overrun visible, except for a padded final AAC packet outside its track."""
    samples = pcm(video, 0, duration+.2)
    if len(samples) <= round(duration*RATE):
        return samples, 0
    data = subprocess.check_output(["ffprobe","-v","error","-select_streams","a:0",
        "-show_entries","stream=codec_name,start_time,duration,sample_rate","-of","json",
        str(Path(video).resolve())])
    for track in json.loads(data)["streams"]:
        if track.get("codec_name") != "aac":
            continue
        try:
            rate = int(track["sample_rate"])
            start = float(track["start_time"])
            length = float(track["duration"])
        except (KeyError, ValueError, TypeError):
            continue
        if rate <= 0 or not math.isfinite(length):
            continue
        stop = round(length*RATE)
        padding = len(samples)-stop
        if (abs(start)<.001 and abs(length-duration)<.001 and
                0 < padding <= math.ceil(1024*RATE/rate)+1):
            return samples[:stop], padding
    return samples, 0


@contextmanager
def reader(file, fps, size, frames=None, *, rgb_window=None, max_edge=480):
    check_rate(file, fps)
    info = probe(file)
    require((info["width"],info["height"]) == size, "视频尺寸与时间表不符")
    # Decode sequentially without interpolating duplicate frames. Validate PTS
    # independently, since a VFR export can have the expected average rate.
    timestamps = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "V:0",
                  "-show_frames", "-show_entries", "frame=best_effort_timestamp_time", "-of", "json",
                  str(Path(file).resolve())])
    rows = json.loads(timestamps)["frames"]
    if frames is not None:
        require(len(rows) == frames, f"成片帧数 {len(rows)} 与时间表 {frames} 不符")
    if rgb_window is not None:
        require(len(rows)>=rgb_window[1], "视频帧数不足，检查对照范围")
    for i,row in enumerate(rows):
        require(abs(float(row.get("best_effort_timestamp_time", "inf"))-i/fps) < max(.0011,.1/fps),
                f"第 {i} 帧时间戳与 CFR 时间表不符，请检查片头偏移或可变帧率")
    w,h = size
    factor = min(1, max_edge/max(w,h))
    sw,sh = max(1,round(w*factor)), max(1,round(h*factor))
    if rgb_window is None:
        vf, fmt, shape = f"scale={sw}:{sh}:flags=area,format=gray", "gray", (sh,sw)
    else:
        a,b = rgb_window
        vf, fmt, shape = f"trim=start_frame={a}:end_frame={b},format=rgb24", "rgb24", (h,w,3)
    stride = math.prod(shape)
    cmd = ["ffmpeg","-nostdin","-v","error","-xerror","-i",str(Path(file).resolve()),
           "-map","0:V:0","-vf",vf,"-fps_mode","passthrough","-f","rawvideo","-pix_fmt",fmt,"-"]
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as proc:
        def get():
            raw = proc.stdout.read(stride)
            require(len(raw) == stride, "视频解码提前结束")
            pixels = np.frombuffer(raw, np.uint8).reshape(shape)
            return pixels if rgb_window is not None else pixels.astype(np.int16)
        try:
            yield get
            require(not proc.stdout.read(1) and proc.wait() == 0, "解码错误或实际总帧数不符")
        finally:
            if proc.poll() is None:
                proc.kill()


def inspect(plan, report, args, note):
    fps, shots = plan["fps"], plan["shots"]
    size = (plan.get("width"), plan.get("height"))
    require(all(type(x) is int and x > 0 for x in size), "--video 需在时间表注明 width / height")
    total = shots[-1]["end"]
    selected, windows = set(), []
    for event in report["direction"]["events"]:
        n = event["shot"]
        shot = shots[n-1]
        f = event["frame"]
        selected.update([max(0,f-1),f,min(total-1,f+1)])
        if event["via"] == "hold":
            continue
        roi = event.get("roi")
        if not roi and event["via"] == "action":
            roi = shot.get("performance",{}).get("roi")
        if roi:
            check_roi(roi, plan)
        # Never let a neighbouring cut count as evidence for an interior action.
        lo = max(1, shot["frame"] + int(event["via"] != "cut"), f-5)
        hi = min(shot["end"], f+6)
        if lo < hi:
            windows.append(dict(shot=n, id=event.get("musicId"), frame=f, roi=roi,
                                first=lo, end=hi, via=event["via"], changes=[]))
    for n,s in enumerate(shots,1):
        selected.add((s["frame"]+s["end"]-1)//2)
        p = s.get("performance")
        if p:
            selected.update(s["frame"]+k[0] for k in p["keys"])
            if not p.get("roi"):
                note("missingROI", [n], "主动作未圈定成片区域，全屏变化无法独立核对表演")
            else:
                windows.append(dict(shot=n, id=None, frame=None, roi=p["roi"],
                                    first=s["frame"]+p["keys"][0][0]+1,
                                    end=s["frame"]+p["keys"][-1][0]+1, via="performance", changes=[]))
    lines = report.get("lyrics",{}).get("lines",[])
    for cue in lines:
        selected.update([cue["first"],(cue["first"]+cue["end"]-1)//2,cue["end"]-1])
    selected.update([0,total-1])
    def pixels(a, roi):
        if not roi:
            return a
        x,y,w,h = roi
        kx,ky = a.shape[1]/size[0], a.shape[0]/size[1]
        return a[int(y*ky):math.ceil((y+h)*ky),int(x*kx):math.ceil((x+w)*kx)]

    differences, luminance, previous = [], [], None
    overlap = {}
    for n,s in enumerate(shots,1):
        if "keepClear" in s:
            check_roi(s["keepClear"],plan)
    space=None
    if lines and args.clean_video:
        from type_space import SpaceCheck
        space=SpaceCheck(plan,lines)
    shot_index = 0
    with ExitStack() as stack:
        get = stack.enter_context(reader(args.video, fps, size, total))
        clean = stack.enter_context(reader(args.clean_video, fps, size, total)) if args.clean_video else None
        active, pending = [], sorted(windows, key=lambda r: -r["first"])
        for f in range(total):
            frame = get()
            luminance.append(round(float(frame.mean()),2))
            background = clean() if clean else frame
            if clean:
                ink = frame-background
                mask = abs(ink)>36
                differences.append(float(mask.mean()))
                while shots[shot_index]["end"] <= f:
                    shot_index += 1
                s = shots[shot_index]
                roi = s.get("keepClear",s.get("performance",{}).get("roi"))
                if space and differences[-1]>=.0003:
                    space.observe(f,background,mask,s.get("keepClear"))
                if roi and differences[-1]>=.0003:
                    patch = pixels(mask,roi)
                    blocked = float(patch.mean())
                    fraction = float(patch.sum()/mask.sum())
                    info = overlap.setdefault(shot_index+1,dict(shot=shot_index+1,roi=roi,peakFrame=f,
                          peakArea=0,inkInside=0,overlapFrames=0,explicit="keepClear" in s))
                    if blocked > info["peakArea"]:
                        info.update(peakFrame=f,peakArea=round(blocked,5),inkInside=round(fraction,5))
                    if blocked>=.01 and fraction>=.1:
                        info["overlapFrames"]+=1
            if previous is not None:
                delta = abs(background-previous)
                while pending and pending[-1]["first"] <= f:
                    active.append(pending.pop())
                active = [r for r in active if f < r["end"]]
                for r in active:
                    # Optical evidence, not an estimate of skeletal velocity.
                    if r["via"] == "type":
                        change = pixels(abs(ink-prev_ink) if clean else abs(frame-prev_final),r["roi"])
                    else:
                        change = pixels(delta,r["roi"])
                    r["changes"].append(float(np.mean(change>12)))
            previous, prev_final = background, frame
            if clean:
                prev_ink = ink
    for r in windows:
        values = r.pop("changes")
        peak = int(np.argmax(values))
        r["changedFraction"] = round(values[peak],6)
        # Preserve competing edges (preparation, contact, release). Never
        # break a tie by silently choosing the edge nearest the planned beat.
        r["peaks"] = [i+r["first"] for i,v in enumerate(values)
                      if v >= max(.001,.9*values[peak]) and (not i or v>values[i-1])
                      and (i+1==len(values) or v>=values[i+1])]
        r["peak"] = peak+r["first"] if len(r["peaks"]) == 1 else None
        if r["frame"] is not None and r["peak"] is not None:
            r["deltaFromPlan"] = r["peak"]-r["frame"]
        if r["via"] == "type" and clean and not r["peaks"]:
            note("quietType", [r["shot"]], f'第 {r["frame"]} 帧附近歌词差异层无明显变化，核对词组入场与强调')
        if r["via"] == "performance" and not r["peaks"]:
            note("quietROI", [r["shot"]], "主动作区域缺可辨帧差，复看原尺寸、遮挡或冻结画面")
        if r["via"] == "action" and not r["peaks"]:
            note("weakEvent", [r["shot"]], f'第 {r["frame"]} 帧附近局部变化微弱，复核停顿和落点')
    for overlap_row in overlap.values():
        if overlap_row["explicit"] and overlap_row["overlapFrames"]>=max(1,math.ceil(.15*fps)):
            note("typeOverlap", [overlap_row["shot"]], f'第 {overlap_row["peakFrame"]} 帧附近歌词进入指定留白区，核对动作可读性')
    result = dict(frames=total, regions=windows, lyricComparison=[], typeOverlaps=list(overlap.values()), samples=[],
                  limits="帧差受运镜、照明与遮挡影响。峰值不等于动作抵达，需看姿势、听实际重读并逐句核字。")
    # Highlight large, abrupt full-frame luminance excursions for manual review.
    result["brightnessEdges"] = [i+1 for i,d in enumerate(np.diff(luminance)) if abs(d)>25]
    if lines and not clean:
        note("typeUnverified", [], "缺同版无字对照，未测歌词像素。需逐句核对成片")
    if clean:
        mask = np.zeros(total, bool)
        word_frames=[]
        for line in lines:
            lo,hi = line["first"], line["end"]
            require(0 <= lo < hi <= total, "歌词帧号超出成片")
            mask[lo:hi] = True
            visible = np.flatnonzero(np.array(differences[lo:hi]) >= .0003)
            delta = np.asarray(differences[lo:hi])
            # A blurred or scattered exit often covers *more* pixels than the readable line.
            # Prefer visible frames after the last onset and before the outgoing animation.
            cfg = plan.get("typography",{})
            rows = cfg.get("cues")
            row = {**cfg, **rows[line["cue"]-1]} if rows is not None else cfg
            entry = row.get("inDur",min(.5,(hi-lo)/fps*.4))
            tail = row.get("outDur",min(.25,(hi-lo)/fps*.25))
            last = (row.get("onsets") or [lo/fps])[-1]
            steady = max(lo/fps+entry, last+(entry if row.get("enter","glide")=="glide" else 0))
            accent = (row.get("focus") or {}).get("at")
            if accent is not None:
                steady=max(steady,accent+.18)
            at = math.ceil(steady*fps-1e-9)
            off = math.floor(hi-tail*fps)
            if report["lyrics"]["mode"]=="static":
                at,off=lo,hi
            pool = visible[(visible+lo>=at)&(visible+lo<off)]
            if not len(pool):
                pool = visible
            hold = pool[delta[pool]>=.82*delta[pool].max()] if len(pool) else []
            sample = int(lo+hold[len(hold)//2]) if len(hold) else (lo+hi-1)//2
            placement=space.result(line["cue"],at,off) if space else {}
            word_frames.append((line["cue"],sample,placement.get("riskFrame",sample)))
            result["lyricComparison"].append(dict(cue=line["cue"], reviewFrame=sample, placement=placement, visibleFrames=len(visible),
                    first=int(lo+visible[0]) if len(visible) else None, maxFraction=round(max(differences[lo:hi]),5)))
            if len(visible) < max(1,(hi-lo)*.2):
                note("missingTextPixels", line["shots"], f'第 {line["cue"]} 句与无字版的可见差异不足，请查歌词遮挡或缺轨')
        if getattr(args,"type_sheet",None):
            require(word_frames,"没有可比较的歌词行，请核对 --check-lyrics")
            if len(word_frames)>50:
                word_frames=[word_frames[round(i*(len(word_frames)-1)/49)] for i in range(50)]
                result["typeSubset"]=True
            items=[(i,f,label) for i,held,risk in word_frames for f,label in [(held,"Read"),(risk,"Check")]]
            unique=sorted({f for i,f,label in items})
            with decoded(args.video,unique) as paths:
                by_frame=dict(zip(unique,paths))
                mosaic([(by_frame[f],None,f"Cue {i:02}    {label}    F{f:04}    {f/fps:.3f}s")
                        for i,f,label in items],args.type_sheet,2)
        stray = np.flatnonzero((np.array(differences)>.001) & ~mask)
        if len(stray):
            result["offCueFrames"] = stray.tolist()
            note("dirtyReference", [], f"无歌词区第 {stray[0]} 帧起共 {len(stray)} 帧有差异，检查清屏、时间舍入与无字版剪辑")
    if args.audio:
        x = pcm(args.audio,plan.get("start",0),plan["duration"])
        y, padding = presented_audio(args.video,plan["duration"])
        require(min(len(x),len(y)) >= 1, "音频为空")
        rows, ok = check_audio(x,y,fps)
        ok = bool(ok and abs(len(y)/RATE-plan["duration"])<.04 and abs(len(x)/RATE-plan["duration"])<.01)
        result["audio"] = dict(aligned=ok, windows=rows, rate=RATE, trailingPadding=padding)
        if not ok:
            note("audio", [], "原声对齐未确认，请查静音、重混、时长和音轨偏移")
    if args.sheet:
        ordered = sorted(selected)
        if len(ordered) > 100:
            ordered = [ordered[round(i*(len(ordered)-1)/99)] for i in range(100)]
            result["sampledSubset"] = True
        with decoded(args.video, ordered) as paths:
            mosaic([(path,None,f"F{f:04}    {f/fps:.3f}s") for f,path in zip(ordered,paths)],args.sheet,4)
        result["samples"] = ordered
    return result


def connected_count(changed):
    """Ignore isolated codec specks. Keep one-pixel-wide diagonal strokes."""
    linked = np.zeros_like(changed)
    for a,b in ((np.s_[:-1,:],np.s_[1:,:]),(np.s_[:,:-1],np.s_[:,1:]),
                (np.s_[:-1,:-1],np.s_[1:,1:]),(np.s_[:-1,1:],np.s_[1:,:-1])):
        pair = changed[a] & changed[b]
        linked[a] |= pair
        linked[b] |= pair
    return int(np.count_nonzero(linked))


def check_held(plan, video, reference, note, *, registrations=None):
    """Compare the encoded final to an otherwise identical frozen-character pass.

    Decode at delivery resolution. A difference is necessary, not sufficient:
    an unrelated overlay or compression can also change pixels.
    """
    shots, fps = plan["shots"], plan["fps"]
    size = plan["width"],plan["height"]
    end = shots[-1]["end"]
    require(registrations or any(s.get("pngRig") for s in shots), "缺 pngRig 或有眼睑区域的 eyeLids，不能核对冻结人物版")
    result=[]
    with reader(video,fps,size,end,rgb_window=(0,end)) as final, \
         reader(reference,fps,size,end,rgb_window=(0,end)) as held:
        for n,s in enumerate(shots,1):
            face=(registrations or {}).get(n)
            roi = (s.get("expression") or {}).get("roi",s.get("keepClear")) if s.get("pngRig") else None
            if roi is not None:
                check_roi(roi,plan)
                x,y,w,h=roi
            peak=focus=count=raw_peak=raw_focus=0
            when=local=None
            for f in range(s["frame"],s["end"]):
                a,b=final(),held()
                if not s.get("pngRig") and face is None:
                    continue
                # Select pixels with a large change in any channel. Do not
                # mistake proof that an exposure changed for pose recognition.
                diff = np.abs(a.astype(np.int16)-b) > 36
                changed = diff[:,:,0] | diff[:,:,1] | diff[:,:,2]
                if face is not None:
                    face.observe(f-s["frame"],f,a,changed,connected_count)
                raw_peak = max(raw_peak,int(np.count_nonzero(changed)))
                pixels = connected_count(changed)
                if pixels:
                    count+=1
                if pixels > peak:
                    peak,when=pixels,f
                if roi:
                    area = changed[y:y+h,x:x+w]
                    raw_focus = max(raw_focus,int(np.count_nonzero(area)))
                    inside = connected_count(area)
                    if inside>focus:
                        focus,local=inside,f
            if not s.get("pngRig") and face is None:
                continue
            if not peak:
                note("noScreenMotion",[n],"冻结人物后成片无明显差异，核对是否画到镜外、被遮挡或误用同一视频")
            elif roi and not focus and (s.get("expression") or {}).get("eyeBeats")!=[]:
                note("quietFace",[n],"指定区域与冻结版差异不明显。复查位置、景别和表演可读性，有意闭眼或保持表情可保留")
            result.append(dict(shot=n,changedFrames=count,peakPixels=peak,peakFrame=when,
                               rawPeakPixels=raw_peak,roiRawPeakPixels=raw_focus if roi else None,
                               roi=roi,roiPeakPixels=focus if roi else None,roiPeakFrame=local))
            if face is not None:
                result[-1]["face"]=face.finish(n,note)
    return result
