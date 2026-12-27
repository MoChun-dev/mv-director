# 潮汐 · 由空间过渡到平面

无声练习，1280×720，24 fps。前 6 秒用 Blender 的可编辑相机，后 3 秒用程序图形。统一用深蓝、海绿、米白和朱红。无震动。先看柱子怎样掠过镜头，再看日轮怎样接到海面。用自己的配乐时重定时间。

从 Skill 根目录开始，需 Blender、FFmpeg、Node 和 npm ci 安装的依赖。使用新的空输出目录。只在独立后台进程运行建片脚本。已有目标文件时换目录。

```sh
blender -b --factory-startup --python-exit-code 1 -P examples/tide/flight.py -- build/tide/Tide.blend
blender -b build/tide/Tide.blend -o "$PWD/build/tide/frame-" -a
node scripts/render.cjs examples/tide/flat.json build/tide/flat.mp4
ffmpeg -n -framerate 24 -start_number 1 -i build/tide/frame-%04d.png -i build/tide/flat.mp4 -filter_complex "[0:v]setsar=1[a];[1:v]setsar=1[b];[a][b]concat=n=2:v=1:a=0[v]" -map "[v]" -c:v libx264 -crf 16 -pix_fmt yuv420p -movflags +faststart build/tide/Tide-3D-2D.mp4
```

- [3D](flight.py) 在标记 37 入廊，79 贴水，97 穿出，115 起减速停住。调整 Flight 的位置、旋转和相机数据的焦距关键帧。若改变终点，检查日轮中心是否仍能交接。
- [2D](flat.json) 的 beats 控制[环境图层](../../effects/environment/index.cjs)的潮峰反转、日出和飞鸟。日出和飞鸟从镜头开头计拍，潮峰跟随全片拍表。
