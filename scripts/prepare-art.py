"""Prepare explicitly selected GPT illustrations. One output directory per project style."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

METHOD = "esrgan60_l0"


def find_tool():
    name = "gpt-anime-denoise"
    custom = os.environ.get("GPT_ANIME_DENOISE_DIR")
    roots = [Path(custom).expanduser()] if custom else [
        Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")/"skills"/name,
        Path.home()/".agents"/"skills"/name,
        Path(__file__).resolve().parents[2]/name,
    ]
    for root in roots:
        if (root/"denoise.py").is_file():
            return root.resolve()
    raise ValueError("未找到 gpt-anime-denoise，请指定 GPT_ANIME_DENOISE_DIR。原图未改动")


def digest(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
        return h.hexdigest()


def verify(source, output):
    from PIL import Image, ImageOps
    with Image.open(source) as raw, Image.open(output) as result:
        original = ImageOps.exif_transpose(raw)
        if result.format != "PNG" or original.size != result.size:
            raise ValueError(f"{source.name} 输出格式或尺寸异常")
        if original.convert("RGBA").getchannel("A").tobytes() != result.convert("RGBA").getchannel("A").tobytes():
            raise ValueError(f"{source.name} 透明通道改变")


def write_json(path, data):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    Path(f.name).replace(path)


def prepare(a, root):
    out = a.out.resolve()
    sources = list(dict.fromkeys(p.resolve() for p in a.images))
    for p in sources:
        if not p.is_file() or out in p.parents or p.stem.endswith("_"+METHOD):
            raise ValueError(f"请传入输出目录以外的原始图片文件：{p}")
    out.mkdir(parents=True, exist_ok=True)
    profile = out/"profile.json"
    state = json.loads(profile.read_text("utf-8")) if profile.exists() else {}
    if profile.exists() and (not isinstance(state, dict) or state.get("format") != "mv-director/art-v1"):
        raise ValueError("输出目录已有其他配置，请指定独立目录")
    strength = a.l0 if a.l0 is not None else state.get("l0", .001)
    if type(strength) not in (int, float) or not math.isfinite(strength) or not 0 <= strength <= 1:
        raise ValueError("L0 强度应在 0 到 1 之间")
    config = {"format": "mv-director/art-v1", "method": METHOD, "l0": strength, "tool": digest(root/"denoise.py")}
    if any(state.get(k) != v for k, v in config.items()):
        state = dict(config, reviewed=False)
    # Bind the visual decision to the exact raw file, candidate and method.
    if a.accept:
        if state.get("reviewed") or not isinstance(state.get("sample"), dict):
            raise ValueError("没有待检查的首图，请先去掉 --accept 生成样张")
        if state["sample"].get("source") != digest(sources[0]):
            raise ValueError("首图已变，请先重新生成样张")
    ready = state.get("reviewed") is True or a.accept
    selected = sources if ready else sources[:1]
    results = {}
    with tempfile.TemporaryDirectory(dir=out) as scratch:
        tmp = Path(scratch)
        batch = {}
        for p in selected:
            src = digest(p)
            key = hashlib.sha256((src+json.dumps(config, sort_keys=True)).encode()).hexdigest()[:24]
            target = out/(key+"_"+METHOD+".png")
            results[p] = target
            if not target.exists() and key not in batch:
                # Unique stems prevent collisions between equally named art files.
                copy = tmp/(key+p.suffix)
                shutil.copyfile(p, copy)
                batch[key] = copy
        if batch:
            subprocess.run([sys.executable, str(root/"denoise.py"), *map(str, batch.values()),
                            "--out", str(tmp), "--method", METHOD, "--l0", str(strength)],
                           stdout=sys.stderr, check=True)
        for p, target in results.items():
            verify(p, target if target.exists() else tmp/target.name)
        first = results[sources[0]]
        sample = {"source": digest(sources[0]), "result": digest(first if first.exists() else tmp/first.name)}
        if a.accept and sample != state["sample"]:
            raise ValueError("样张内容改变，请重新对比")
        for target in set(results.values()):
            if not target.exists():
                (tmp/target.name).replace(target)
    if not state.get("reviewed"):
        write_json(profile, dict(config, reviewed=ready, sample=sample))
    return {"status": "ready" if ready else "review_sample", "l0": strength,
            "images": {str(p):str(t) for p, t in results.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("images", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True, help="Dedicated clean directory for this style")
    parser.add_argument("--l0", type=float, help="Override saved strength and review again")
    parser.add_argument("--accept", action="store_true", help="Agent inspected this sample and accepts the style")
    a = parser.parse_args()
    try:
        root = find_tool()
        venv = root/".venv"
        python = venv/("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if python.is_file() and Path(sys.prefix).resolve() != venv.resolve():
            return subprocess.call([str(python), str(Path(__file__).resolve()), *sys.argv[1:]])
        print(json.dumps(prepare(a, root), ensure_ascii=False, indent=2))
    except (OSError, ValueError, ImportError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
