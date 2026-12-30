"""Read back the same character-plate decisions used by the drawing queue."""
import json
from pathlib import Path
import subprocess

from direction import digest, require


def verify_plates(plan, base, final, report, note):
    job = subprocess.run(["node", Path(__file__).with_name("art-budget.cjs")],
                         input=json.dumps(plan), capture_output=True, text=True)
    require(not job.returncode, job.stderr.strip() or "请复核原画复用关系")
    info = json.loads(job.stdout)
    shots = {s.get("rowId") or f"shot_{n}": (n, s) for n, s in enumerate(plan["shots"], 1)}
    for item in info["candidates"]:
        note("tryReuse", [shots[k][0] for k in (item["with"],item["id"])], item["reason"])
    if not final or not info["reuses"]:
        return info

    # Different cues and image filenames can still use the same base. Tiles
    # are part of its identity. A file digest alone conflates an entire atlas.
    cache = {}
    def key(shot):
        root = base
        source = shot
        if shot.get("pngRig"):
            file = base / shot["pngRig"]
            root, source = file.parent, json.loads(file.read_text(encoding="utf8"))
        if not source.get("image"):
            return None
        file = (root / source["image"]).resolve()
        if not file.is_file():
            return None
        if file not in cache:
            cache[file] = digest(file)
        return cache[file], source.get("crop")

    for use in info["reuses"]:
        a,left = shots[use["fromRow"]]
        b,right = shots[use["id"]]
        x,y = key(left),key(right)
        if x is None or y is None:
            use["sourceCheck"]="unmeasured"
            note("reuseUnmeasured",[a,b],"无法自动定位单张人物底图，复看分层工程的输入映射")
        elif x != y:
            use["sourceCheck"]="mismatch"
            note("reuseMismatch",[a,b],"复用同底图的声明与实际文件或图集裁片不一致。改用同一底图，在合成时裁景；重画应单独计入")
            for field in ("blocking","unresolved"):
                report[field]=sorted(set(report[field]) | {a,b})
        else:
            use["sourceCheck"]="sameInput"
    return info


def verify_cutouts(plan,base,report,note):
    """Use the same crop and alpha checks as the source queue. No image writes."""
    proc=subprocess.run(["node",Path(__file__).with_name("cutout.cjs"),"--audit"],
                        input=json.dumps(dict(base=str(base),shots=plan["shots"])),
                        capture_output=True,text=True)
    require(not proc.returncode,proc.stderr.strip() or "请核对人物底色和透明通道")
    rows=json.loads(proc.stdout)
    blocked=set()
    for row in rows:
        n=row["shot"]
        check=row.get("review",{})
        if row.get("mismatch"):
            note("cutoutBacking",[n],f"实际底色 {row['type']} 与人物绑定不符。核对未锐化原图、绿幕键和透明通道")
            blocked.add(n)
        if check.get("damaged"):
            note("cutoutDamage",[n],f"人物透明层有 {check['holes']} 处疑似针孔和 {check['spots']} 个孤点，检查发丝、肩线和高光，先修底图")
            blocked.add(n)
        if check.get("checkRim"):
            note("cutoutRim",[n],"透明交界的白色或绿色像素较密。检查深、浅和实际场景底色，区分画出的轮廓光与漏底")
    for key in ("unresolved","blocking"):
        report[key]=sorted(blocked.union(report[key]))
    return dict(plates=rows,blocking=sorted(blocked))
