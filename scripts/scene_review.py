"""Director annotations. These are prompts for review, never pixel-level findings."""
from collections import defaultdict
import re

MODES = {"2d", "2.5d", "3d", "still"}
CUES = {"action", "scene", "space", "cut", "light", "type", "hold"}
IMPACT = {"hit", "shake", "punch", "jitter", "震动", "抖动", "振动", "冲击", "震屏", "抖屏"}
SHAKY = re.compile(r"shake|jitter|震屏|抖屏|震动|振动|抖动|镜震|轻晃", re.I)
FLAT = {"动", "运动", "背景动", "背景运动", "动态", "推进", "推近", "拉远", "推拉", "缩放",
        "平移", "push", "zoom", "pan", "运镜", "无", "固定", "静止", "不动"} | IMPACT


def scene_notes(shots, repeat, note, fps):
    flags = defaultdict(list)
    counts = {"marked": 0, "shakeOnly": 0, "withImpact": 0}
    run = []
    pulses = []

    def flush():
        if len(run) >= repeat:
            flags["impactRun"].extend(dict.fromkeys(run))
        run.clear()

    for i, shot in enumerate(shots, 1):
        def field(key):
            value = shot.get(key, "")
            if not isinstance(value, str):
                raise ValueError(f"镜头 {i} 的 {key} 应为文字")
            return value.strip().lower()

        mode, action = field("sceneMode"), field("sceneAction")
        if not mode:
            flags["sceneMode"].append(i)
        elif mode not in MODES:
            raise ValueError(f"镜头 {i} 的 sceneMode 需为 2d / 2.5d / 3d / still")
        elif mode == "still":
            if not field("stillReason"):
                flags["still"].append(i)
        elif not action or action in FLAT:
            flags["sceneAction"].append(i)
        if mode == "3d" and (not field("reveal") or field("camera") in ("", "3d", "运镜", "炫酷")):
            flags["reveal"].append(i)

        cues = shot.get("accents", [])
        if not isinstance(cues, list):
            raise ValueError(f"镜头 {i} 的 accents 需为数组")
        fx = shot.get("fx") or []
        impact = ((isinstance(fx, list) and any(str(f).lower() in IMPACT for f in fx))
                  or bool(SHAKY.search(re.sub(r"(?:不|无|关闭|取消|no |without )(?:震动|振动|抖动|shake|jitter)", "", field("camera"))))
                  or field("camera") in IMPACT)
        # Custom transforms can recur between accents, without a new shot.
        frames = shot.get("impactFrames", [])
        if (not isinstance(frames, list) or
                any(type(f) is not int or not 0 <= f < shot["end"] - shot["frame"]
                    or (j and f <= frames[j-1]) for j, f in enumerate(frames))):
            raise ValueError(f"镜头 {i} 的 impactFrames 需为镜内递增帧号")
        hits = set(frames)
        tagged = any(isinstance(c, dict) and (c.get("shake") or
                     str(c.get("via")).strip().lower() in IMPACT) for c in cues)
        if (isinstance(fx, list) and "hit" in fx) or (impact and not frames and not tagged):
            hits.add(0)
        if not cues:
            if hits:
                flags["impactUnknown"].append(i)
                run.append(i)
            else:
                flush()  # An unmarked cut provides no evidence of a repeated effect.
        last = -1
        for cue in cues:
            if not isinstance(cue, dict):
                raise ValueError(f"镜头 {i} 的重音应为对象")
            f, via, event = cue.get("frame"), cue.get("via"), cue.get("event", "")
            if type(f) is not int or not 0 <= f < shot["end"] - shot["frame"] or f < last or (f == last and "musicId" not in cue):
                raise ValueError(f"镜头 {i} 重音需用镜内递增帧号，首帧为 0，不含终点")
            if not isinstance(via, str) or not isinstance(event, str) or type(cue.get("shake", False)) is not bool:
                raise ValueError(f"镜头 {i} 检查 via / event / shake 的类型")
            via = via.lower().strip()
            if via not in CUES | IMPACT:
                raise ValueError(f"镜头 {i} 重音 via 无效，参见 beat-sync.md")
            last = f
            counts["marked"] += 1
            only = via in IMPACT or event.strip().lower() in IMPACT
            if only:
                counts["shakeOnly"] += 1
                if i not in flags["shakeOnly"]:
                    flags["shakeOnly"].append(i)
            elif not event.strip():
                flags["event"].append(i)
            # Built-in hit only fires at shot entry, not on all accents in the shot.
            if only or cue.get("shake") or f in hits:
                hits.add(f)
                counts["withImpact"] += 1
                run.append(i)
            else:
                flush()
        pulses.extend((shot["frame"] + f, i) for f in sorted(hits))
    flush()
    # Independent of the run check: spaced pulses can still dominate a phrase.
    counts["impactCount"] = len(pulses)
    left = 0
    dense = set()
    for j, (frame, _) in enumerate(pulses):
        while frame - pulses[left][0] >= 6 * fps:
            left += 1
        if j - left + 1 >= 4:
            dense.update(k for _, k in pulses[j-3:j+1])
    if dense:
        flags["impactDense"] = sorted(dense)
    prompts = {
        "impactDense": "6 秒内至少 4 次镜头冲击。核对是否自动叠加了固定周期缩放，逐处比较关闭版",
        "sceneMode": "补背景选型，未标注不能判断画面是否在动",
        "still": "说明为何静止、何时打破，避免整张插画只做推拉",
        "sceneAction": "写出场景内部变化或层间视差，整张图推拉不够",
        "reveal": "3D 镜头补机位路径及落点揭示，固定机位可用物体运动揭示",
        "shakeOnly": "震动独自承担落点。去掉震动，让动作、光影、切镜或停顿命中",
        "impactUnknown": "检测到冲击但没标重音，核对是否另有主动作",
        "impactRun": "连续重音都有冲击。关掉震动看节奏，保留最有意义的一次",
        "event": "写出命中这一帧，观众具体看见的变化",
    }
    for code, ids in flags.items():
        if ids:
            note(code, list(dict.fromkeys(ids)), prompts[code])
    if not counts["marked"]:
        note("coverage", [], "未标 accents，无法核对重音由谁承担")
    return counts
