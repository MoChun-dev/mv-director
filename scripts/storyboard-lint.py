"""Check shot metadata, never infer style from pixels or modify the edit."""
import argparse
from collections import defaultdict
import json
import math
from review_common import timeline, number
from scene_review import scene_notes

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("plan")
p.add_argument("--repeat", type=int, default=3, help="Occurrences before suggesting review")
p.add_argument("--director", action="store_true", help="Review staging, beat actions, camera and coverage")
p.add_argument("--check-lyrics", action="store_true", help="Require vocal status and check the lyric track")
p.add_argument("--strict", action="store_true", help="Exit 1 if any review notes")
a = p.parse_args()
if a.repeat < 2:
    p.error("重复提示阈值至少为 2")
try:
    plan = timeline(a.plan)
except (ValueError, OSError) as e:
    p.error(str(e))

shots = plan["shots"]
notes = []
uses = defaultdict(list)
energy = defaultdict(list)
base = plan.get("style") or next((s["style"] for s in shots if s.get("style")), None)
last, run = None, 0
weak = {"", "展示", "出现", "显示", "淡入", "淡出", "画面", "无"}


def note(code, ids, message):
    notes.append({"code": code, "shots": ids, "message": message})


for n, s in enumerate(shots, 1):
    if s.get("action", "").strip() in weak:
        note("action", [n], "补上观众能看懂的动作或有意静止的理由")
    if s.get("style") and s["style"] != base and not s.get("styleReason", "").strip():
        note("style", [n], f"画法偏离 {base}，核对角色或确认切换范围")
    for key in ("image", "motif", "poseId"):
        value = s.get(key, "").strip()
        if value:
            uses[key, value].append(n)
    camera = s.get("camera", "").strip().lower()
    if any(k in camera for k in ("推进", "推近", "慢推", "快推", "缓推", "push", "zoom in")):
        camera = "push"
    run = run+1 if camera == last else 1
    last = camera
    if camera not in ("", "固定", "静止", "hold", "static") and run == a.repeat:
        note("camera", list(range(n-run+1, n+1)), "连续相似运镜 " + camera)
    if s.get("animated") and not s.get("keyPoses"):
        note("poses", [n], "检查主动作是否有可读的关键姿势")
    if s.get("section") and "intensity" in s:
        energy[s["section"]].append((n, s["intensity"], s["end"]-s["frame"]))

for (key, value), ids in uses.items():
    if len(ids) >= a.repeat:
        note(key, ids, f"{value} 重复 {len(ids)} 次，逐次核对新增信息")
for left, right in (("verse", "chorus"), ("主歌", "副歌")):
    if left in energy and right in energy:
        def mean(rows):
            return sum(v*w for _, v, w in rows) / sum(w for _, _, w in rows)
        if abs(mean(energy[left])-mean(energy[right])) < 0.1:
            note("contrast", [r[0] for r in energy[left]+energy[right]], "主副歌计划强度接近，确认是否刻意")
fields = ("action", "camera", "image", "motif", "animated", "intensity", "section",
          "role", "framing", "handoff", "poseId")
coverage = {key: sum(key in s and (not isinstance(s[key], str) or bool(s[key].strip()))
                     for s in shots) for key in fields}
extra = {}


def check_lyrics():
    """Compare the effective text intervals with the shot grid, not audio or pixels."""
    vocals = plan.get("hasVocals")
    mode = plan.get("lyricMode", "dynamic" if vocals else "off")
    if type(vocals) is not bool:
        raise ValueError("请先试听并填写布尔值 hasVocals，不能由空歌词推断为无演唱")
    if mode not in ("off", "static", "dynamic"):
        raise ValueError("lyricMode 应为 dynamic、static 或 off")
    if mode == "off":
        return {"mode": mode, "lines": []}
    cfg = plan.get("typography", {})
    if not isinstance(cfg, dict):
        raise ValueError("typography 应为对象")
    rows = cfg.get("cues")
    if rows is None:
        raw = plan.get("lyrics", [])
        rows = [dict(at=t, text=text, end=raw[i+1][0] if i+1 < len(raw) else plan["duration"])
                for i, (t, text) in enumerate(raw)]
    if not isinstance(rows, list):
        raise ValueError("typography.cues 应为数组")
    lines = []
    moving = False
    fps = plan["fps"]
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not isinstance(row.get("text"), str):
            raise ValueError(f"第 {i} 条歌词缺少文字")
        start, end = row.get("at"), row.get("end")
        if not (number(start) and number(end) and 0 <= start < end <= plan["duration"]):
            raise ValueError(f"第 {i} 条歌词时间无效")
        if not row["text"].strip():
            continue
        first, last = math.ceil(start*fps), math.ceil(end*fps)
        if first >= last:
            raise ValueError(f"第 {i} 条歌词没有可见帧")
        style = {**cfg, **row}
        onsets = row.get("onsets", [])
        if not isinstance(onsets, list) or not all(number(t) and start <= t < end for t in onsets):
            raise ValueError(f"第 {i} 条歌词词级时间无效")
        moving |= (style.get("enter", "pop") != "cut" or style.get("hold", "still") != "still"
                   or style.get("exit", "shrink") != "cut" or len(set(onsets)) > 1)
        ids = [n for n, shot in enumerate(shots, 1) if shot["frame"] < last and shot["end"] > first]
        lines.append(dict(cue=i, first=first, end=last, shots=ids))
    if not lines:
        raise ValueError("歌词轨为空，核对 lyrics 或优先使用的 typography.cues")
    if mode == "dynamic" and not moving:
        raise ValueError("全轨静态，请补动态排字。用户指定静态时设 lyricMode 为 static")
    return {"mode": mode, "lines": lines}


if a.check_lyrics or (a.director and ("hasVocals" in plan or "lyricMode" in plan)):
    try:
        extra["lyrics"] = check_lyrics()
    except ValueError as e:
        p.error(str(e))
elif a.director and ("audio" in plan or plan.get("lyrics") == []):
    note("vocals", [], "试听后标记 hasVocals 并运行 --check-lyrics，空轨不能说明无人声")
if a.director:
    try:
        extra["accents"] = scene_notes(shots, a.repeat, note, plan["fps"])
    except ValueError as e:
        p.error(str(e))
    for key, prompt in (("role", "这镜让观众新知道或感受到什么？"),
                        ("framing", "标明景别，检查连续人脸近景和空镜的安排"),
                        ("handoff", "下一镜接什么动作、视线或声音？")):
        missing = [i for i, s in enumerate(shots, 1)
                   if not s.get(key, "").strip() and not (key == "handoff" and i == len(shots))]
        if missing:
            note(key, missing, prompt)
    for key in ("camera", "motif", "animated"):
        if not coverage[key]:
            note("coverage", [], f"未标 {key}，无法核对相关问题")
    if not (coverage["image"] or coverage["poseId"]):
        note("coverage", [], "未标 image 或 poseId，无法核对原画复用")
    first = 0
    sizes = [s.get("framing", "").strip().lower() for s in shots]
    for end in range(1, len(sizes)+1):
        if end == len(sizes) or sizes[first] != sizes[end]:
            if sizes[first] and end-first >= a.repeat:
                note("framing", list(range(first+1, end+1)),
                     f"连续{sizes[first]}，确认是否需要保留同景别、切局部或留空镜")
            first = end
print(json.dumps({"shots": len(shots), "baseStyle": base, "fields": coverage, **extra, "notes": notes},
                 indent=2, ensure_ascii=False))
if notes and a.strict:
    raise SystemExit(1)
