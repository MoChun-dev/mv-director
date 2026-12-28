"""Read-only timeline helpers. Local shot seconds, zero-based decoded frames."""
from fractions import Fraction
import json
import math
from pathlib import Path
import subprocess
import tempfile
from direction import bind
from contextlib import contextmanager


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def absolute_shots(plan):
    """Normalize a custom edit with absolute [song seconds, label, optional marks] rows."""
    start, end = plan.get("start"), plan.get("end")
    if not number(start) or not number(end) or not 0 <= start < end:
        raise ValueError("原曲秒数组需提供 0 ≤ start < end")
    length = end - start
    if "duration" in plan and (not number(plan["duration"]) or abs(plan["duration"]-length) > 1e-9):
        raise ValueError("duration 与 end - start 不符")
    plan["duration"] = length
    shots = []
    for i, row in enumerate(plan["shots"], 1):
        if not (isinstance(row, list) and len(row) in (2, 3) and number(row[0])
                and isinstance(row[1], str)):
            raise ValueError(f"镜头 {i} 应为 [原曲秒, 镜头名, 可选标注对象]，不能混用片内秒")
        marks = row[2] if len(row) == 3 else {}
        if not isinstance(marks, dict) or {"at", "frame", "end"} & marks.keys():
            raise ValueError(f"镜头 {i} 的标注应为对象，不可改写时间或帧号")
        shots.append({"at": row[0]-start, "action": row[1], **marks})
    plan["shots"] = shots


def timeline(path):
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(p, dict):
        raise ValueError("裸数组缺少时基，请用含 fps、start、end、shots 的对象")
    rows = p.get("shots")
    absolute = isinstance(rows, list) and bool(rows) and isinstance(rows[0], list)
    if absolute:
        absolute_shots(p)
    fps, duration, start = p.get("fps"), p.get("duration"), p.get("start", 0)
    if not all(map(number, (fps, duration, start))) or min(fps, duration) <= 0 or start < 0:
        raise ValueError("检查 fps、duration 和原曲起点 start")
    shots = p.get("shots")
    if "style" in p and not isinstance(p["style"], str):
        raise ValueError("style 应为主画法名称")
    if not isinstance(shots, list) or not shots:
        raise ValueError("shots 不能为空")
    lyrics = p.get("lyrics", [])
    if not isinstance(lyrics, list):
        raise ValueError("lyrics 应为时间和文字的数组")
    prev = -1
    for cue in lyrics:
        if not (isinstance(cue, list) and len(cue) == 2 and number(cue[0]) and isinstance(cue[1], str)):
            raise ValueError("歌词应为 [秒, 文字]")
        if absolute:
            cue[0] -= start
        if not 0 <= cue[0] < duration or cue[0] <= prev:
            raise ValueError("歌词时间需在片段内递增，与镜头使用同一时间基准")
        prev = cue[0]
    # Absolute cues switch at the first frame at or after the cue. Native plans
    # follow render.cjs and Blender (nearest frame, ties round up).
    end = math.ceil(fps * duration - 1e-9)
    prev = -1
    for i, s in enumerate(shots, 1):
        t = s.get("at") if isinstance(s, dict) else None
        if not number(t) or not 0 <= t < duration or (i == 1 and t != 0):
            raise ValueError(f"镜头 {i} 的 at 越界，第一镜应从片内 0 秒开始")
        f = math.ceil(t * fps - 1e-9) if absolute else math.floor(t * fps + 0.5)
        if not prev < f < end:
            raise ValueError(f"镜头 {i} 与前镜重帧、逆序或超出总帧数")
        for key in ("action", "image", "motif", "camera", "style", "styleReason", "section", "proof", "lyric",
                    "role", "framing", "handoff", "poseId"):
            if key in s and not isinstance(s[key], str):
                raise ValueError(f"镜头 {i} 的 {key} 应为文字")
        if "animated" in s and type(s["animated"]) is not bool:
            raise ValueError(f"镜头 {i} 的 animated 应为布尔值")
        poses = s.get("keyPoses", [])
        if not isinstance(poses, list) or not all(isinstance(v, str) and v.strip() for v in poses):
            raise ValueError(f"镜头 {i} 的 keyPoses 应为姿势名数组")
        if "intensity" in s and not (number(s["intensity"]) and 0 <= s["intensity"] <= 1):
            raise ValueError(f"镜头 {i} 的 intensity 应在 0–1 之间")
        s["frame"] = prev = f
    for s, e in zip(shots, [s["frame"] for s in shots[1:]] + [end]):
        s["end"] = e
    bind(p)
    return p


def video_rate(video):
    # A matching average rate is a sanity check, not proof of constant timestamps.
    try:
        raw = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "V:0",
                                       "-show_entries", "stream=avg_frame_rate", "-of", "json",
                                       str(Path(video).resolve())])
        rate = float(Fraction(json.loads(raw)["streams"][0]["avg_frame_rate"]))
        if rate <= 0:
            raise ValueError
        return rate
    except (subprocess.CalledProcessError, KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
        raise ValueError("无法核对视频帧率") from None


def check_rate(video, fps):
    if abs(video_rate(video) - fps) > .001:
        raise ValueError("视频平均帧率不匹配，先核对导出版本")


@contextmanager
def decoded(video, frames):
    """Decode in presentation order, including distinct frames with identical pixels."""
    if not frames or len(frames) > 100 or frames[0] < 0 or sorted(set(frames)) != frames:
        raise ValueError("每张检查 1–100 个递增帧号")
    expr = "+".join(f"eq(n\\,{f})" for f in frames)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i",
                        str(Path(video).resolve()), "-map", "0:V:0", "-vf", "select=" + expr,
                        "-vsync", "0", "-frames:v", str(len(frames)), str(Path(tmp) / "%04d.png")],
                       check=True)
        files = sorted(Path(tmp).glob("*.png"))
        if len(files) != len(frames):
            raise ValueError("视频帧数不足，检查导出范围与帧号")
        yield files


def save(image, path):
    path = Path(path)
    if path.suffix.lower() != ".png":
        raise ValueError("请用新的 .png 输出路径")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as dest:
        image.save(dest, format="PNG")


def mosaic(items, out, cols, native=False):
    """One crop per shot, in displayed pixels after metadata rotation."""
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    if not 1 <= cols <= 12 or not 1 <= len(items) <= 100:
        raise ValueError("每页 1–100 格，每行 1–12 格")
    cols = min(cols, len(items))
    font = ImageFont.load_default(size=16)
    for i, (path, crop, label) in enumerate(items):
        with Image.open(path) as src:
            w, h = src.size
            if crop is not None:
                if not isinstance(crop, (list, tuple)) or len(crop) != 4 or any(type(n) is not int for n in crop):
                    raise ValueError(f"{label} 裁剪格式应为 x y w h")
                x, y, cw, ch = crop
                if min(x, y) < 0 or min(cw, ch) <= 0 or x+cw > w or y+ch > h:
                    raise ValueError(f"{label} 裁剪超出 {w}x{h}")
                w, h = cw, ch
            if i == 0:
                tw, th = (w, h) if native else (384, 216)
                size = ((tw+12)*cols+12, (th+44)*math.ceil(len(items)/cols)+12)
                if size[0]*size[1] > 64000000:
                    raise ValueError("原尺寸拼图太大，请减少帧数或缩小裁剪范围")
                board = Image.new("RGB", size, "#10131d")
                draw = ImageDraw.Draw(board)
            if native and (w, h) != (tw, th):
                raise ValueError("原尺寸逐帧图需保持相同尺寸")
            im = src.crop((x, y, x+w, y+h)) if crop is not None else src
            im = im.convert("RGBA")
            if not native:
                im = ImageOps.contain(im, (tw, th), Image.Resampling.LANCZOS)
            left, top = 12 + i % cols*(tw+12), 12 + i//cols*(th+44)
            board.paste(im, (left+(tw-im.width)//2, top+(th-im.height)//2), im)
            draw.text((left, top+th+6), label if tw >= 130 else label.split()[0],
                      fill="#9ce6dc", font=font)
    save(board, out)
