"""Read a single CoPulse snapshot. Produce local review evidence, never edit a project."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from review_common import check_rate, mosaic

HERE = Path(__file__).resolve().parent
FAILURES = (ValueError, OSError, ImportError, subprocess.SubprocessError)


def run(args):
    p = subprocess.run(args, capture_output=True, text=True, timeout=90)
    if p.returncode:
        raise ValueError(p.stderr.strip()[-600:] or f"exit {p.returncode}")
    return p.stdout


def read_context(args):
    cmd = ["copulse", "context", "--project", str(args.project), "--task", args.task]
    if args.shot is not None:
        cmd.extend(["--shot", str(args.shot)])
    if args.changed:
        cmd.append("--changed")
    data = json.loads(run(cmd))
    if data.get("task") != args.task:
        raise ValueError("请使用支持 --task 的 CoPulse CLI")
    return data


def timing(ctx, out):
    if not ctx["audio"]:
        raise ValueError("缺少音频，只能检查切点帧差")
    plan = {k: ctx[k] for k in ("start", "duration", "fps", "lyrics")}
    plan["shots"] = [dict(at=r["frame"]/ctx["fps"], action=r["action"],
                          lyric=r.get("subtitle", ""), **({"intensity": r["intensity"]} if "intensity" in r else {}))
                     for r in ctx["rows"]]
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp)/"timing.json"
        file.write_text(json.dumps(plan), encoding="utf-8")
        run([sys.executable, "-B", str(HERE/"cue-map.py"), str(file), ctx["audio"], str(out)])


def stills(ctx, out, warnings):
    from PIL import Image
    items = []
    if len(ctx["rows"]) > 100:
        raise ValueError("超过 100 镜，请用 --shot 缩小范围，或用 consistency-sheet.py 分页")
    for row in ctx["rows"]:
        n = row["shot"]
        # Preserve the actual shot numbers even for non-contiguous character appearances.
        for kind in ("image", "layout"):
            file = row[kind]
            if not file:
                continue
            try:
                with Image.open(file) as image:
                    image.load()
            except (OSError, ValueError, Image.DecompressionBombError):
                warnings.append(f"#{n} {kind} 无法解码")
                continue
            if kind == "layout":
                warnings.append(f"#{n} 使用 Layout 检查构图，未核实成图")
            items.append((file, None, f"#{n:02}   {kind}   F{row['frame']}"))
            break
        else:
            warnings.append(f"#{n} 缺可用画面")
    if not items:
        raise ValueError("没有可用的成图或 Layout")
    mosaic(items, out, 3)


def inspect(args, ctx):
    rows = ctx["rows"]
    warnings = list(ctx["warnings"])
    report = {"projectId": ctx["projectId"], "revision": ctx["revision"], "task": args.task,
              "shots": [r["shot"] for r in rows], "warnings": warnings, "tool": "context",
              "status": "partial", "artifact": None}
    if not rows:
        report.update(status="empty", recovery="没有对应改动，请核对保存状态、工程或指定镜号")
        return report
    if args.task == "timing":
        report.update(deltaFrames=ctx["deltaFrames"],
                      offsets={str(r["shot"]): r["offsetFrames"] for r in rows if r["offsetFrames"]})
    out = args.out.absolute()
    if out.suffix.lower() != ".png" or out.exists() or out.is_symlink():
        raise ValueError("请指定新的 .png 文件，保留旧结果")
    try:
        if args.task == "timing":
            timing(ctx, out)
            report["tool"] = "cue-map"
        else:
            if args.video:
                target = next(r for r in rows if r["target"])
                first, end = max(0, target["frame"]-3), min(ctx["frames"], target["frame"]+5)
                try:
                    check_rate(args.video, ctx["fps"])
                    run([sys.executable, "-B", str(HERE/"frame-strip.py"), str(args.video.resolve()),
                         str(out), str(first), str(end)])
                    report.update(tool="frame-strip", frameRange=[first, end])
                except FAILURES as e:
                    warnings.append(f"未核实视频切点，退回静帧对照。{e}")
            if report["tool"] == "context":
                stills(ctx, out, warnings)
                report["tool"] = "mosaic"
        report.update(status="partial" if warnings else "generated", artifact=str(out))
        if warnings:
            report["recovery"] = "只检查已生成部分，补齐缺失素材后用新文件名重跑"
    except FAILURES as e:
        warnings.append(str(e))
        report["recovery"] = "仅返回时间线或镜头信息。检查音源、图片及本地依赖后重跑"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--task", choices=("timing", "consistency", "revision"), required=True)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--shot", type=int)
    scope.add_argument("--changed", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--video", type=Path)
    args = parser.parse_args()
    if args.task == "timing" and (args.shot is not None or args.changed):
        parser.error("节奏图使用完整时间轴，局部帧差用 copulse context --task timing --shot N")
    if args.video and (args.task != "revision" or args.shot is None):
        parser.error("--video 用于 revision --shot N 的切入点检查")
    try:
        result = inspect(args, read_context(args))
    except FAILURES as e:
        result = {"status": "blocked", "error": str(e),
                  "recovery": "检查 copulse --help、项目、范围和输出路径。不要覆盖原工程或旧输出"}
    print(json.dumps(result, ensure_ascii=False))
    return 2 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    sys.exit(main())
