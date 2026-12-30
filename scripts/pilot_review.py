"""Validate a rehearsal by decoding it, not by trusting the stated frame range."""
import subprocess
from pathlib import Path
import numpy as np

from direction import digest, require
from mv import RATE, check_audio, pcm
from screen_review import reader, presented_audio


def has_audio(path):
    return bool(subprocess.check_output(["ffprobe","-v","error","-select_streams","a:0",
        "-show_entries","stream=index","-of","csv=p=0",str(Path(path).resolve())]).strip())


def verify(plan, pilot, path, video=None, source=None):
    first,end=pilot["first"],pilot["end"]
    fps=plan["fps"]
    duration=pilot["endSeconds"]-pilot["startSeconds"]
    result=dict(first=first,end=end,ok=False)
    try:
        require(not video or not Path(path).samefile(video), "请单独渲染短测")
        size=(plan["width"],plan["height"])
        result["sha256"]=digest(path)
        # One compressed pass may round differently. Compare every frame at review scale.
        with reader(path,fps,size,end-first,max_edge=320) as get:
            frames=[get() for _ in range(end-first)]
        result["frames"]=len(frames)
        if video:
            errors=[]
            with reader(video,fps,size,plan["shots"][-1]["end"],max_edge=320) as get:
                for f in range(plan["shots"][-1]["end"]):
                    actual=get()
                    if first<=f<end:
                        diff=np.abs(actual-frames[f-first])
                        errors.append((float(diff.mean()),float((diff>30).mean())))
            result["maxLumaError"]=round(max(m for m,_ in errors),3)
            bad=[first+i for i,(mean,area) in enumerate(errors) if mean>4 or area>.01]
            require(not bad, f"短测画面与成片不同，首批不符帧 {bad[:5]}")
            result["pictureMatched"]=True
        sound=source or (video if video and has_audio(video) else None)
        if sound or plan.get("hasVocals") or plan.get("audio"):
            require(has_audio(path),"有声片需原速有声短测")
            expected=pcm(sound,(plan.get("start",0) if source else 0)+first/fps,duration) if sound else None
            actual,_=presented_audio(path,duration)
            require(abs(len(actual)-round(duration*RATE))<RATE*.035,"试剪音轨时长不符")
            if expected is not None:
                windows,ok=check_audio(expected,actual,fps)
                result["audioWindows"]=windows
                require(ok or (not windows and np.std(actual)<1e-4),"短测音轨未对齐")
            else:
                require(not video, "成片缺少音轨")
        result["ok"]=True
    except (ValueError, OSError, subprocess.CalledProcessError, StopIteration) as exc:
        result["error"]=str(exc) or "未找到视频流"
    return result
