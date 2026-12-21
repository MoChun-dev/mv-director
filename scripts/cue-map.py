"""Plot a local timeline against an original song or a trimmed soundtrack."""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from mv import pcm, RATE
from review_common import number, save, timeline

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("plan")
p.add_argument("audio")
p.add_argument("out")
p.add_argument("--excerpt", action="store_true", help="Audio is already trimmed to project zero")
p.add_argument("--font", help="Local TrueType or OpenType font for lyrics")
a = p.parse_args()
try:
    plan = timeline(a.plan)
    length = plan["duration"]
    audio = pcm(a.audio, 0 if a.excerpt else plan.get("start", 0), length)
    if len(audio) < max(1, (length-.01)*RATE):
        p.error("音频不足。已截取的片段需加 --excerpt")
    cues = plan.get("lyrics", [])
    for cue in cues:
        if not (isinstance(cue, list) and len(cue) == 2 and number(cue[0])
                and 0 <= cue[0] < length and isinstance(cue[1], str)):
            p.error("lyrics 使用 [片内秒, 文字]，时间须在片段内")
    if any(b[0] <= c[0] for c, b in zip(cues, cues[1:])):
        p.error("歌词时间需递增")
    paths = ["/System/Library/Fonts/Hiragino Sans GB.ttc", "C:/Windows/Fonts/msyh.ttc",
             "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]
    font = a.font or next((s for s in paths if Path(s).exists()), None)
    def face(size):
        return ImageFont.truetype(font, size) if font else ImageFont.load_default(size=size)
    normal, small = face(19), face(15)
except (ValueError, OSError) as e:
    p.error(str(e))

W, H, left, right = 1600, 540, 148, 1552
width = right-left
img = Image.new("RGB", (W,H), "#101621")
d = ImageDraw.Draw(img)
white, muted, mint, orange = "#f4f6fc", "#a3b3cd", "#75e3cc", "#ffb884"


def x(t):
    return left + round(width*t/length)


def text(px, py, string, color=white, f=normal, space=None):
    string = str(string).replace("\n", " ")
    if space is not None:
        if space < 12:
            return
        string = string[:space//3+1]
        if d.textlength(string, font=f) > space:
            while string and d.textlength(string + "..", font=f) > space:
                string = string[:-1]
            string += ".."
    d.text((px, py), string, fill=color, font=f)


shots = plan["shots"]
text(32, 21, "MV   /   CUE MAP", mint)
text(945, 21, f"{len(shots)} shots     /     {plan['fps']} fps     /     song in {plan.get('start',0):.3f}s     /     local time")
for i in range(11):
    xx = x(length*i/10)
    d.line((xx,94,xx,480), fill="#263347")
    text(xx-17, 65, f"{length*i/10:.2f}", muted, small)
for top, name in [(139,"AUDIO"),(242,"SHOTS"),(317,"LYRICS"),(405,"INTENSITY")]:
    text(24, top, name, muted, small)

# Each bin measures RMS, normalized within this excerpt. Silence stays flat.
edges = np.linspace(0, len(audio), width+1, dtype=int)
squares = np.r_[0., np.cumsum(audio.astype(float)**2)]
rms = np.sqrt(np.diff(squares[edges]) / np.maximum(1, np.diff(edges)))
for j, amp in enumerate(rms / max(1e-8, rms.max())):
    v = round(54*amp)
    d.line((left+j,154-v,left+j,154+v), fill=mint)
if not cues:
    cues = [(s["at"], s["lyric"]) for s in shots if "lyric" in s]
for i, s in enumerate(shots):
    t = s["at"]
    l = x(t)
    r = x(shots[i+1]["at"] if i+1 < len(shots) else length)
    d.line((l,99,l,220), fill="#5a8296")
    if r-l < 2:
        continue
    d.rectangle((l,226,r-2,282), fill=("#263b53", "#354e68")[i%2])
    text(l+7,241,f"{i+1:02}   {s.get('text') or s.get('action','')}",white,normal,r-l-13)
    if "intensity" in s:
        y = 464-round(89*s["intensity"])
        d.rectangle((l,y,r-2,464), fill="#543f37")
        d.line((l,y,r-2,y), fill=orange, width=3)
if not cues:
    text(left+7,315,"No lyrics marked", muted, small)
for i, (t, line) in enumerate(cues):
    l, r = x(t), x(cues[i+1][0]) if i+1<len(cues) else right
    d.line((l,302,l,348), fill=orange,width=2)
    text(l+9,312,line,white,normal,r-l-14)
text(left,495,"Audio = relative RMS     /     Intensity = planned visual emphasis (0-1)     /     Blank = unmarked",muted,small)
save(img, a.out)
