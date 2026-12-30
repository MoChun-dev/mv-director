"""Render one built-in edit and its matched review passes into a fresh directory."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

TOOLS = Path(__file__).resolve().parent


def finish(args):
    plan, out = args.plan.resolve(), args.output.resolve()
    config = json.loads(plan.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("shots"),list):
        raise ValueError("请提供内置时间表。已有视频或自编渲染器直接用 storyboard-lint.py")
    out.mkdir(parents=True, exist_ok=False)
    lint = [sys.executable, "-B", TOOLS/"storyboard-lint.py", plan, "--creative", "--check-lyrics"]
    if args.score:
        lint.extend(["--score",args.score])

    surfaced=set()
    def review(name, flags=()):
        path = out/name
        with path.open("x", encoding="utf-8") as f:
            result = subprocess.run([*lint, *flags], stdout=f)
        if result.returncode not in (0,1) or not path.stat().st_size:
            raise ValueError("请按上面的提示修正时间表或媒体文件")
        report = json.loads(path.read_text(encoding="utf-8"))
        for item in report["notes"]:
            if item["code"].startswith(("eye","blink","cutout","protect","hairIsolation","noScreenLid","mouth",
                    "cameraMismatch","cameraSpeed","cameraHold","allHeld","missingMarks","headJump","scaleJump","footSlip","pilotMismatch","outsideBindings","unreliableLayer","invalidBinding","flatWarp","unregisteredMotion","unsealedActor")):
                key=(item["code"],tuple(item["shots"]),item["message"])
                if key not in surfaced:
                    print("复看",item["shots"],item["message"],file=sys.stderr)
                    surfaced.add(key)
        if result.returncode or report["performance"]["unresolved"]:
            print(json.dumps(report["watchFirst"],ensure_ascii=False),file=sys.stderr)
            print(f"请先处理 {path} 中的表演或歌词缺项。",file=sys.stderr)
            raise SystemExit(1)
        return report

    draft = review("plan-review.json")
    lyrics = draft["lyrics"]
    if lyrics.get("renderer") == "custom":
        raise ValueError("自编文字请用原合成器导出成片和无字版，再用 storyboard-lint.py 核对")
    for item in draft["watchFirst"]["tryEdits"]:
        print("镜头",item["shots"],item["experiment"],flush=True)
    actor = draft["performance"]
    sound = config.get("audio")
    if not sound and config.get("hasVocals"):
        raise ValueError("演唱片请在时间表写入 audio。单独诊断无声排版用 render.cjs")

    def render(name, *flags, audio=False):
        engine = "export.cjs" if audio else "render.cjs"
        subprocess.run(["node", TOOLS/engine, plan, out/name, *flags], check=True)

    png = any(shot.get("pngRig") for shot in config["shots"])
    faces = []
    if png:
        proof = subprocess.run(["node", TOOLS/"face-proof.cjs", plan, out/"faces.png"],
                               capture_output=True, text=True)
        if proof.returncode:
            raise ValueError(proof.stderr.strip())
        faces = json.loads(proof.stdout)
    pilot = draft["direction"]["pilot"]
    pilot_flags = []
    if pilot.get("required"):
        render("pilot.mp4", "--pilot", out/"plan-review.json", audio=bool(sound))
        pilot_flags = ["--pilot-video",out/"pilot.mp4"]
        review("pilot-review.json",pilot_flags)
    render("final.mp4","--trace",out/"motion.json",audio=bool(sound))
    check = [*pilot_flags, "--video",out/"final.mp4","--motion",out/"motion.json","--page",out/"review.html"]
    if sound:
        check.extend(["--audio",plan.parent/sound])
    if actor["animated"] or actor["held"]:
        check.extend(["--acting-sheet",out/"acting.png"])
    if png:
        render("held.mp4","--freeze-png")
        # Bind the exact reference pass used in this comparison as well as the final.
        record = out/"motion.json"
        trace = json.loads(record.read_text(encoding="utf8"))
        digest=sha256()
        with (out/"held.mp4").open("rb") as stream:
            for block in iter(lambda:stream.read(1024*1024),b""):
                digest.update(block)
        trace["heldVideoSha256"]=digest.hexdigest()
        record.write_text(json.dumps(trace,ensure_ascii=False),encoding="utf8")
        check.extend(["--held-video",out/"held.mp4"])
    if lyrics["lines"]:
        render("clean.mp4","--no-text")
        check.extend(["--clean-video",out/"clean.mp4","--type-sheet",out/"lyrics.png"])
    if args.compare_video:
        check.extend(["--compare-video",args.compare_video])
    if args.annotations:
        check.extend(["--annotations",args.annotations])
    if args.acting_review:
        check.extend(["--acting-review",args.acting_review])
    try:
        result = review("review.json",check)
    except (SystemExit,ValueError):
        # Keep the rejected evidence available for inspection, never call it final.
        (out/"final.mp4").rename(out/"candidate.mp4")
        page=out/"review.html"
        if page.is_file():
            page.write_text(page.read_text(encoding="utf8").replace('"src":"final.mp4"','"src":"candidate.mp4"'),encoding="utf8")
        raise
    print(json.dumps(dict(review=str(out/"review.html"),shots=result["shots"],
          pngShots=len(result["performance"]["png"]),lines=len(lyrics["lines"]),
          reviewNotes=len(result["notes"]),faceSheets=faces,humanReview="原速看切点、眼线、唇形、发根和文字"),
          ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("plan",type=Path)
    cli.add_argument("output",type=Path,help="New directory, never overwrite a previous pass")
    cli.add_argument("--score",type=Path)
    cli.add_argument("--acting-review",type=Path)
    cli.add_argument("--annotations",type=Path)
    cli.add_argument("--compare-video",type=Path)
    try:
        finish(cli.parse_args())
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        cli.error(str(error))
