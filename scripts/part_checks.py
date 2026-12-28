"""Check a transparent cutout before animation. Never infer the shape of a face."""
from pathlib import Path
import numpy as np
from PIL import Image

from direction import check_roi, finite, require, text


def cutout(layer, base):
    with Image.open(Path(base)/layer["image"]) as im:
        rect = layer.get("crop", [0, 0, *im.size])
        check_roi(rect, dict(width=im.width, height=im.height))
        x, y, w, h = rect
        return im.crop((x, y, x+w, y+h)).convert("RGBA")


def border_runs(alpha, pin):
    """Only long consecutive runs are suspicious. Allow the attachment at a pivot."""
    require(isinstance(pin, list) and len(pin) == 2 and
            all(finite(v) and 0 <= v <= 1 for v in pin), "pin 需为裁片内支点比例")
    px, py = pin
    clipped = {}
    for side, edge, gap, center in [
            ("left", alpha[:,0], px, py), ("right", alpha[:,-1], 1-px, py),
            ("top", alpha[0], py, px), ("bottom", alpha[-1], 1-py, px)]:
        transitions = np.diff(np.r_[0, edge > 128, 0])
        for a, b in zip(np.flatnonzero(transitions == 1), np.flatnonzero(transitions == -1)):
            if gap <= .05 and a-1 <= center*len(edge) <= b+1:
                continue
            if b-a >= max(6, .04*len(edge)):
                clipped[side] = max(clipped.get(side, 0), int(b-a))
    return clipped


def review_cutouts(shots, base, note):
    """Skip face patches, baked sequences, full plates and deliberately cropped parts."""
    seen = {}
    for number, shot in enumerate(shots, 1):
        for layer in shot.get("layers", []):
            if (layer.get("role") != "part" or not layer.get("image") or
                    any(k in layer for k in ("cels", "blink", "span", "feather", "matte")) or
                    text(layer.get("edgeReason"))):
                continue
            key = repr((layer["image"], layer.get("crop"), layer.get("pin")))
            if key not in seen:
                try:
                    im = cutout(layer, base)
                    alpha = np.asarray(im.getchannel("A"))
                    seen[key] = border_runs(alpha, layer.get("pin", [.5,.5])) if np.mean(alpha < 16) > .05 else {}
                except (OSError, ValueError, TypeError) as err:
                    note("cutoutSource", [number], f'{layer["id"]} 未能核实裁片，{err}')
                    continue
            if seen[key]:
                note("cutoutEdge", [number], f'{layer["id"]} 裁片边界有连续实色 {seen[key]}，检查是否露直边')

