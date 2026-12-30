"""Local audio map, beat grid and an opt-in, lossless timeline merge."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from mv import RATE, pcm
from review_common import number, timeline
from direction import digest


def measure(x):
    # 10 ms novelty and RMS, bounded FFT working set for long tracks.
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(x, 256), 512)[::160]
    flux, rms = [], []
    prev = np.zeros(257)
    for start in range(0, len(windows), 1024):
        block = windows[start:start+1024]
        rms.extend(np.sqrt(np.mean(block**2, axis=1)))
        a = np.log1p(30*np.abs(np.fft.rfft(block*np.hanning(512), axis=1)))
        flux.extend(np.maximum(0, np.diff(a, axis=0, prepend=prev[None])).sum(axis=1))
        prev = a[-1]
    def norm(v):
        return np.clip(v / max(1e-5, np.percentile(v, 98), max(v)*.25), 0, 1)
    return norm(np.array(flux)), norm(np.array(rms))


def grid(v):
    if len(v) < 100 or max(v) < .02:
        return []
    # Seek regular spacing, then keep measured transients and allow drift.
    peaks = [i for i in range(len(v)) if v[i] >= .18 and
             i == max(0, i-7)+np.argmax(v[max(0,i-7):i+8])]
    if len(peaks) < 3:
        return []
    a = np.zeros(len(v))
    a[peaks] = v[peaks]
    sm = np.convolve(a, np.hanning(11), 'same')
    corr = [float(sm[:-k]@sm[k:]) for k in range(31, 87)]
    period = int(np.argmax(corr))+31
    if max(corr) < (sm@sm)*.12:
        return []
    scores, links = [], []
    for j, pos in enumerate(peaks):
        best, link = 0, -1
        for i in range(j-1, -1, -1):
            gap = pos-peaks[i]
            if gap > period*3.4:
                break
            steps = max(1, round(gap/period))
            penalty = 7*math.log(gap/(steps*period))**2 + .36*(steps-1)
            if scores[i]-penalty > best:
                best, link = scores[i]-penalty, i
        scores.append(best+a[pos])
        links.append(link)
    indexes, k = [], int(np.argmax(scores))
    while k >= 0:
        indexes.append(peaks[k])
        k = links[k]
    return sorted(indexes) if len(indexes) >= 3 else []


def analyse(x, plan, replace=False):
    fps, duration = plan["fps"], plan["duration"]
    flux, energy = measure(x)
    n = math.ceil(duration*fps-1e-9)
    times = np.arange(n)/fps
    beats = plan.get("beats", []) if not replace else []
    if not isinstance(beats, list) or any(type(t) not in (float,int) or not 0 <= t < duration
                or (i and beats[i-1] >= t) for i,t in enumerate(beats)):
        raise ValueError("invalid local beat grid")
    source = "provided" if beats else "estimated"
    if not beats:
        beats = [i/100 for i in grid(flux) if i/100 < duration]
    tempo = [round(60/(b-a),2) for a,b in zip(beats,beats[1:])]
    bpm = float(np.median(tempo)) if tempo else None
    def strength(t):
        f = round(t*100)
        return float(max(flux[max(f-4,0):f+5],default=0))
    meter = plan.get("meter",4)
    if type(meter) is not int or not 1 <= meter <= 16:
        raise ValueError("meter must be 1..16")
    bar = []
    if len(beats) >= meter*2:
        start = max(range(meter),key=lambda k:np.mean([strength(t) for t in beats[k::meter]]))
        bar = beats[start::meter]
    # Report candidate energy boundaries, not verse or chorus labels.
    levels = [float(np.mean(energy[k:k+100])) for k in range(0,max(1,math.ceil(duration*100)),100)]
    cuts = [0]
    for i in range(2,len(levels)-1):
        if i-cuts[-1] >= 3 and abs(np.mean(levels[i-2:i])-np.mean(levels[i:i+2]))>.23:
            cuts.append(i)
    sections = [dict(start=a,end=b,energy=round(float(np.mean(levels[a:math.ceil(b)])),3))
                for a,b in zip(cuts,cuts[1:]+[duration])]
    quiet = np.flatnonzero(np.diff(np.r_[False, energy<.035, False]))
    rests = [[float(a/100),float(min(b/100,duration))] for a,b in zip(quiet[::2],quiet[1::2]) if b-a>=25]
    pulses = [i/100 for i,v in enumerate(flux) if v>.65 and i/100<duration and
              i == max(0,i-7)+np.argmax(flux[max(0,i-7):i+8])]
    return dict(fps=fps,start=plan.get('start',0),duration=duration,beatSource=source if beats else "unknown",
                beats=beats,medianBpm=bpm,intervalBpm=tempo,barCandidates=bar,sections=sections,
                rests=rests,attacks=pulses,energy=np.interp(times*100,np.arange(len(energy)),energy).round(4).tolist())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan',type=Path,help="Timeline or audio range: fps, duration, optional start and clip-relative beats. Only --merge requires shots.")
    parser.add_argument('audio',type=Path)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--merge',type=Path,help="New timeline next to source with beats and energy")
    parser.add_argument('--replace-beats',action='store_true')
    args=parser.parse_args()
    raw=json.loads(args.plan.read_text(encoding='utf8'))
    # Before storyboarding there is only a clip range. Never invent a first shot.
    range_only = isinstance(raw, dict) and raw.get('shots', []) == []
    if range_only:
        if args.merge:
            parser.error('--merge 需要含分镜的片内秒时间表。只分析音频请省略 --merge。')
        fps, start, duration = raw.get('fps'), raw.get('start', 0), raw.get('duration')
        if not all(map(number, (fps, start, duration))) or fps <= 0 or duration <= 0 or start < 0:
            parser.error('只分析音频需提供正数 fps、duration 和非负 start（默认 0）')
        if 'end' in raw and (not number(raw['end']) or abs(raw['end'] - start - duration) > 1e-9):
            parser.error('end 与 start + duration 不符')
        p = raw
    else:
        p = timeline(args.plan)
    if not range_only and isinstance(raw['shots'][0],list):
        p['beats']=[v-p.get('start',0) for v in raw.get('beats',[]) if p.get('start',0)<=v<p['end']]
    if args.merge and (args.merge.resolve().parent != args.plan.resolve().parent or
                       isinstance(raw['shots'][0],list) or args.merge.exists() or args.out.resolve()==args.merge.resolve()):
        parser.error("Merge requires a new sibling file and a local-time object timeline")
    x=pcm(args.audio,p.get("start",0),p["duration"])
    if not len(x) or len(x)<(p['duration']-.01)*RATE:
        parser.error('audio too short')
    report=analyse(x,p,args.replace_beats)
    report["sourceSha256"]=digest(args.audio)
    with args.out.open('x',encoding='utf8') as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
    if args.merge:
        raw.update(beats=report['beats'],energy=report['energy'])
        if report['medianBpm'] and (args.replace_beats or not raw.get('bpm')):
            raw['bpm']=report['medianBpm']
        with args.merge.open('x',encoding='utf8') as f:
            json.dump(raw,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:report[k] for k in ['beatSource','medianBpm','sections','rests']}))
