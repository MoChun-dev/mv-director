# 从时间线渲染到交付

这些命令在 Skill 根目录运行。需要 Node.js 20+、npm、带 libx264 和 AAC 的 FFmpeg 及 ffprobe。首次执行 npm ci。纯文档和选择器无需安装画布依赖。先跑 [8 秒示例](../examples/mini-demo/README.md) 检查环境。

## 新建项目

复制 [时间线模板](../assets/timeline-template.json) 到独立工程目录，例如 work/timeline.json。把有权使用的歌曲放在同目录，在 JSON 顶层加一个 audio 字段，值为文件名。无声试剪可以省略。可按[项目示例](../assets/project-template/README.md)在每个镜头添加 image 字段。

- width、height 是偶数像素，fps 是整数帧率。start 是音源起点秒数，duration 是项目长度秒数。镜头 at 和以下命令的区间都从项目零点起算。原曲 12 至 20 秒的项目用 start = 12、duration = 8，首镜 at = 0。
- bpm 必填正数。可在顶层写 beats，如 [0.16,0.68,1.15]，填片内每拍秒数，严格递增且小于 duration。拍间线性插值，两端沿最近间距外推。只有一拍时按 bpm 以该拍为零，无拍表时以项目起点为零。beats 驱动取用 beat / phase 的图层，不改变剪辑点。镜头起点舍入到最近帧，终点不含。局部导出的起点应对齐一帧。
- colors 依次为底色、文字、主强调、辅助强调，使用六位十六进制色值。shots 按 at 严格递增，不得落在同一帧。fx 取自[动效索引](../effects/INDEX.md)。图片与音频相对 JSON 解析，仅使用可信本地素材。图片按填满裁切。
- 镜内可设 `"bgFx":["rain"],"image":"actor.png","fx":["title"]`。角色图需透明留空，全幅不透明图会遮住背景。sceneMode、sceneAction、accents、impactFrames 只供规划和检查，不会自动创建动效。
- 人物局部表演按[单图分层](png-performance.md)使用 `pngRig` 代替该镜的 image。背景和前景用 layers。角色原画、复杂骨骼、视频图层和歌词识别另行准备。已有剪辑工程优先保留其时间和素材关系。

## 成片和对照一起出

内置时间表先做难镜，核对原画与表演后用一条命令出整段。要求新的输出目录。音源相对时间表，试听后填写 hasVocals。无声测试不写 audio。`--score`、`--annotations` 和 `--compare-video` 按需追加。

```sh
.venv/bin/python scripts/finish.py work/timeline.json build/take01
```

先看 plan-review.json 里的 watchFirst。已确定的人物镜头缺表演或停顿依据时先修计划。命令自动生成 final.mp4、motion.json 和适用的冻结版、无字版、表演与歌词拼图。核对 review.json，打开 review.html 逐帧比较，再按原速复看。自编渲染、外部工程或旧片诊断沿用[独立核对](directing.md)，避免用内置渲染覆盖已有合成。

## 先单帧，再带声片段，最后全段

```sh
node scripts/preview.cjs work/timeline.json build/frame.png 2.5
node scripts/render.cjs work/timeline.json build/silent.mp4
node scripts/export.cjs work/timeline.json build/clip.mp4 2 4
node scripts/export.cjs work/timeline.json build/full.mp4
node scripts/contact-sheet.cjs build/full.mp4 build/sheet.jpg 0 8 0.5
```

要比较内置 hit 的作用，在 render.cjs 或 export.cjs 命令末尾加 `--no-hit` 并换新文件名。外部运镜、已烘焙的震动和普通推镜保持不变。

两个视频入口都接受可选的开始和结束秒数。输出 H.264，带声时混入 AAC。输出路径需未占用。缩略图参数为起点、终点、步长，最多 100 张，标签为请求的采样时刻。逐帧判断请查原视频时间戳。

用 [mv.py](timeline.md) 做音轨抽查。上例若 start 为 12，局部导出的原曲检查范围为 14 到 16 秒。参考[审片清单](quality-control.md)检查动作、画幅、字形与片尾。
