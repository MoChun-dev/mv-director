"""Every decoded frame in [first, end), with optional pixel-accurate detail crops."""
import argparse
from review_common import decoded, mosaic

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("video")
p.add_argument("out")
p.add_argument("first", type=int)
p.add_argument("end", type=int, help="Exclusive frame number")
p.add_argument("--crop", type=int, nargs=4, metavar=("X", "Y", "W", "H"))
p.add_argument("--cols", type=int, default=4)
p.add_argument("--native", action="store_true", help="1:1 pixel scale")
a = p.parse_args()
if not 0 <= a.first < a.end <= a.first+100:
    p.error("用零基帧号指定 1–100 帧，终点不含")
frames = list(range(a.first, a.end))
try:
    with decoded(a.video, frames) as files:
        mosaic([(path, a.crop, f"F{f}") for path, f in zip(files, frames)],
               a.out, a.cols, a.native)
except (ValueError, OSError) as e:
    p.error(str(e))
