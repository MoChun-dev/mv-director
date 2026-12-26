"""Compare exact video frames, optionally in synchronized A/B pairs."""
import argparse
from contextlib import ExitStack

from review_common import check_rate, decoded, mosaic, video_rate

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("video")
p.add_argument("out")
p.add_argument("first", type=int)
p.add_argument("end", type=int, help="Exclusive frame number")
p.add_argument("--crop", type=int, nargs=4, metavar=("X", "Y", "W", "H"))
p.add_argument("--cols", type=int, default=4)
p.add_argument("--native", action="store_true", help="1:1 pixel scale")
p.add_argument("--step", type=int, default=1, help="Sample every N frames")
p.add_argument("--compare", help="B video, same frame rate, time origin and framing as A")
a = p.parse_args()
if not 0 <= a.first < a.end or a.step < 1:
    p.error("帧号需非负递增，终点不含，采样间隔至少为 1")
if a.compare and a.cols % 2:
    p.error("对照图需要偶数列，每对同帧左右并排")
frames = range(a.first, a.end, a.step)
if len(frames) > (50 if a.compare else 100):
    p.error("最多 100 格或 50 对，请缩短范围或增大 --step")
frames = list(frames)
try:
    with ExitStack() as stack:
        if a.compare:
            check_rate(a.compare, video_rate(a.video))
        files = stack.enter_context(decoded(a.video, frames))
        other = stack.enter_context(decoded(a.compare, frames)) if a.compare else None
        if other:
            from PIL import Image
            with Image.open(files[0]) as left, Image.open(other[0]) as right:
                if left.size != right.size:
                    p.error("两版画幅尺寸不同，无法使用同一像素区域对照")
        items = []
        for i, f in enumerate(frames):
            items.append((files[i], a.crop, f"A:F{f}" if other else f"F{f}"))
            if other:
                items.append((other[i], a.crop, f"B:F{f}"))
        mosaic(items, a.out, a.cols, a.native)
except (ValueError, OSError) as e:
    p.error(str(e))
