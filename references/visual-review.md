# 分镜联审与逐帧审片

先看项目要解决的问题，按需选工具。直接复用正式分镜、原画与已导出片段。检查在内部完成，不新增试画任务或固定的用户审批。所有命令从 Skill 根目录运行，把示例路径换成项目路径。Python 3.9+ 环境执行 `python -m pip install -r requirements.txt`，读视频和音频需 FFmpeg 与 ffprobe。PNG 使用新文件名，不覆盖已有图。

需要带时间码的等间隔缩略图时，可用 `node scripts/contact-sheet.cjs video.mp4 sheet.jpg 0 4 0.5`，参数为起点、终点、步长（秒）。已有合适的抽帧图就复用。要判断接触瞬间，回到候选区间逐帧看。

## 同一张时间表

带时间表的三个审片脚本接受以下两种 JSON，读入时统一到片内秒，不改源文件。

- [标准时间线](../assets/timeline-template.json)用 fps、duration、shots。start 默认 0，每镜 at 与歌词用片内秒，第一镜从 0 开始。镜头起点取最近帧，半帧向上，与随包渲染器一致。
- 自定义工程用 fps、start、end 和原曲秒数组，第一镜从 start 开始，lyrics 同样用原曲秒。镜头从达到该时间的第一帧开始，适用于按时间阈值切镜的成片。第二项作为动作简述，第三项可加标注。单独的裸数组缺起止时间和帧率，需包成如下对象。此格式只供审片，不能直接传给 render.cjs。

```json
{
  "fps": 30, "start": 12, "end": 16,
  "shots": [
    [12, "手放下书", {"role":"归还借物","framing":"特写","handoff":"书落桌的声音","motif":"书","poseId":"put-down","camera":"固定","animated":false}],
    [14, "空椅子停留", {"role":"交代人已离开","framing":"全景","camera":"固定","animated":false}]
  ],
  "lyrics": [[12.2,"再见"],[14.6,""]]
}
```

不要混用两种时基。旧工程只有时间和镜头名时，可在同目录的审片副本中根据实际画面或代码补标，保留源时间和相对路径。以下为可选字段，缺项按未知处理。

| 字段 | 用途 |
| --- | --- |
| 顶层 style、每镜 style / styleReason | 主画法 ID 与有意切换的依据。背景色板、表情和文字特效变化不换 ID |
| role / framing / handoff | 每镜的用途、统一命名的景别和衔接线索。末镜可省略 handoff |
| poseId | 同一原画或图集内同一姿势用同一标识，换裁剪后仍保留。不同姿势可以共用同一个 image 文件 |
| action / camera / motif | 可读动作或停留理由、运镜名、重复意象名。相同对象统一命名 |
| animated / keyPoses | 有角色表演时标 true，列不同的实际姿势。人物有意定格时用 stillReason 说明 |
| motionParts / contactFrames / reactionRequired | [动作验收](motion-review.md)核对局部曲线、接触帧和反馈。可用 --motion 传入实测数据 |
| cameraReason / depthReason | 分开说明运镜揭示与人物纵深位移依据 |
| section / intensity | 主歌、副歌或 verse、chorus。0–1 的预期视觉强度由创作者或 Agent 标注 |
| 顶层 lyrics 或每镜 lyric | 优先用独立起音表，如 `[[0.2,"起句"],[1.8,"下一句"]]`。没有时可按镜头起点标文字 |
| sceneMode / sceneAction | 2d、2.5d、3d 或 still。写出层间运动或环境状态变化。3d 补 camera 路径及 reveal 揭示，still 补 stillReason 留白理由 |
| accents / impactFrames | [重音与镜头冲击](beat-sync.md)，用镜内零基帧，后者可录入自编脚本或 Blender 的实际冲击 |
| proof / image | 优先用合成预览 proof，其次原画 image，相对时间表目录。程序镜头可直接查视频 |
| reviewFrame / reviewCrop | 视频中的零基绝对帧号，须在本镜内。裁剪框为输入画面左上角起算的 [x,y,宽,高] 像素 |

CoPulse 等工具可能在往返时丢失 sceneMode、bgFx 和 accents 等扩展字段。保留完整时间线，导出到新文件，按镜头身份比对并合并创作者的新修改。镜头变长、缩短或拆分后重新对齐标记，不按旧序号盲目覆盖。

## 盲看与画法对照

```sh
python scripts/consistency-sheet.py plan.json order.png --blind
python scripts/consistency-sheet.py plan.json look.png --look --first 1 --count 5
```

两项都能加 --video 指定同帧率的成片。--blind 只放顺序号，先给没读过梗概的人或独立评审看，记录看到的动作和关系，允许答看不清。没有独立评审就注明自审。不要把评审当成必须请创作者批准。代表帧用于查信息顺序，另在原速剪辑里核实停留够不够。

--look 每页最多 12 镜。单镜优先，其次用顶层。同一层优先用 artBible，未填时也识别直接写在该层的 styleMaster。styleMaster 指向画法母图，artBible.reviewCrop 与各镜 reviewCrop 用同一语义范围和宽高比，取相同特征作基准（比如耳根至鼻尖），据实填写各自像素坐标。彩色全图、灰度、局部逐行对比。局部不适用则空着，程序不猜，也不判好坏。原画和成片裁剪坐标可能不同。同页不能混用不同母图或局部。换母图或画法分组各做一张独立对照表，只有抽检原画时可另建小时间表，依次列出相应 image。

## 先看全片

```sh
python scripts/storyboard-lint.py timeline.json --director
python scripts/cue-map.py timeline.json song.wav build/cues.png
python scripts/consistency-sheet.py timeline.json build/board.png
```

- 多镜头制作前用 --director 核对用途、景别、交接、连续同景别及缺失的检查依据。查看 fields 覆盖数。未标的原画、意象和运镜不能靠脚本自动识别。对照画面，确认每次复用增加了什么，或记录有意保持的理由，再继续制作。没有相应内容就略过，不填虚构数据消除提示。
- 分镜检查读取字段，输出镜号、覆盖数量和建议。缺动作、未说明的画法变化、重复原画或意象、连续类似运镜和缺关键姿势都值得复查。同一意象只比较已标注的名称。重复默认从 3 次提醒，可用 --repeat 调整。已标注主副歌的时长加权平均强度相差不足 0.1 时提示确认意图。非法时间线返回 2，审美提示默认不拦截，--strict 下有建议返回 1。无提示也不能判定画风一致。
- 节奏图把相对音量 RMS、切镜、歌词与计划视觉强度放在同一时间轴上。音频若已截到片段起点，加 --excerpt 避免重复截取。中文缺字用 --font 指定字体文件。长句按列宽截短，密集处回看时间表。音量峰不一定是重拍，卡点仍需听看。
- 全片分镜墙先检查景别、视线、色彩、意象和表演是否递进。每页最多 100 镜，长片用 --first 101 --count 100 等继续，检查跨页衔接时留一镜重叠。缺图时如实记录，不能用无关图片补位。

## 再看同角色与切点

```sh
python scripts/consistency-sheet.py timeline.json build/cut.png --video cut.mp4
python scripts/consistency-sheet.py timeline.json build/faces.png --video cut.mp4 --crops
python scripts/consistency-sheet.py timeline.json build/joins.png --video cut.mp4 --cuts
python scripts/frame-strip.py cut.mp4 build/cutpoint.png 56 64
python scripts/frame-strip.py cut.mp4 build/detail.png 88 94 --native --crop 440 220 400 260 --cols 3
```

- 视频须从项目 0 秒开始，按时间表帧率恒帧导出。默认取每镜中间帧，图下注明镜号、镜头起点与取样帧号。中点被遮时用 reviewFrame。--crops 按镜头取框，未指定的镜头保留全画面。比较人脸时以相近头部占比取框，对照本片母图看眼线、比例、阴影、衣领和发型。明确要求只借节奏的参考片不作画风标准。
- --cuts 从 --first 指定的前镜开始，每行一个切点的四帧，每页最多 25 个切点。检查前镜如何引导下一镜的观看位置、动作方向和停顿。极短镜没有足够前后余量时保留重复帧。
- 逐帧条按解码顺序，含首不含尾，每次 1–100 帧。--native 保留原像素，适合局部。用它查看接触前后、眨眼、手部与转场边缘。停留帧不去重。可变帧率素材不能直接拿帧号除帧率算时间。
- 实际打开这些图。记录镜号、可见问题和处理决定，局部修正后按同一时间段复查相邻镜头，再[原速有声验收](quality-control.md)。不要把脚本运行成功写成审美验收通过。

## 动静对照

只比较需要判断的局部。用同一段原画、同一机位和帧率，输出关掉该动作的 A 版和打开的 B 版，也可以用返修前后两版。不要混用不同起点、变速或不同画幅的片段。

```sh
python scripts/frame-strip.py still.mp4 build/hair.png 30 54 --compare moving.mp4 --step 4 --crop 440 220 400 260 --native --cols 4
```

每对左 A 右 B，标签为视频零基帧号。--step 默认 1，增大后只用于找范围，穿帮点再逐帧看。对照图用偶数列，最多 50 对。脚本核对平均帧率和首对画面的像素尺寸，时间起点和构图需自行确认。看清静态轮廓、动作意图和遮挡后，再按原速复看选中版本及前后切点。记录镜号、保留或撤掉的动作和理由。导出后从最终文件核对指定保留项。
