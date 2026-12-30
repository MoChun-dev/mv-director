# Live2D 上半身动作库

**人物 PNG 或图集**直接按[单图分层](png-performance.md)把动作曲线接到画上，不等用户提供模型。只要求动作文件才单独交曲线。

已有模型沿用现成 Cubism 绑定和官方播放器。用[动作定义](../assets/live2d/actions.json)排动作，保留原分镜的机位、节奏与表情意图。相同动作按角色适配一次，之后只改时机和幅度。不要用整张图缩放模仿点头。普通 PNG、三视图、分层 PSD 都不等于已绑定模型。

## 输入与运行

从 Skill 根目录使用 Python 3.9+，只依赖标准库。动作段按片内秒从零开始。先看[8 秒组合示例](../assets/live2d/quiet.json)。命令中的目录是示例，输出必须是新目录。只有 PNG 时按下文 --plan 生成曲线，再用 png-rig.cjs 渲染进镜头。

```sh
python3 scripts/live2d.py --out work/motions
python3 scripts/live2d.py --plan work/cues.json --out work/take01
python3 scripts/live2d.py --model work/actor/actor.model3.json --plan work/cues.json --out work/actor/take01
```

- 每次导出 17 个标准单动作和 quiet 组合。指定 --plan 另导出 performance.motion3.json。manifest.json 列实际参数、跳过项、裁切项、未确认项与模型组索引。完全缺轨时不生成该文件。单动作按 60 fps 采样，组合按输入 fps。所有片段首尾回到默认值。连续表演优先编成同一段，避免动作相互打断。
- 模型模式先在项目内复制整套模型目录，再使用 --model。核对同目录树的 Moc、Textures、可选 Physics 和 DisplayInfo，保留原文件，另建同级 actor.mv.model3.json，追加 MVDirector 动作组。索引见 manifest。按角色分目录，更换版本使用新副本。播放器需要已配置的 Cubism Core 和支持该版本的 SDK，显式播放该组及索引；仅打开模型不会自动播放。此工具不解析 moc3，也不代替绑定和播放器。
- 用 --profile 指定参数映射 JSON。例如 `{"ParamAngleY":{"id":"HeadPitch","range":[-20,0,20]},"ParamHairBack":null}`。范围为实际最小值、静止值、最大值。null 关闭该轨。标准值来自[官方参数表](https://docs.live2d.com/en/cubism-editor-manual/standard-parameter-list/)。DisplayInfo 只是线索，unconfirmed 为 null 表示无该表。务必核对运行时参数 ID、方向、范围及可见变化，缺项时映射、禁用或补绑定。禁止把参数输出直接当成屏幕动作实测。

## 编排规则

模型动作也按[三级权限](motion-review.md#三级权限核验)选取。测试动作含头颈、肩膀、躯干、手脚或饰品时，逐个单开确认绑定、固定点、权重和补底。缺绑定就禁用该轨。PNG 发束、衣摆可共用一组[阵风关键帧](png-performance.md#同一阵风不同的停点)，无需添加身体晃动。

自编模型镜头用 `motionDriver:"model"`，在时间表写相对路径 `modelFile` 和实际映射，如 `"modelParts":{"neck":"ParamAngleX"}`。在该镜的实测行写 `mocSha256` 与 `parameters`（每个参数 ID 对应逐帧实测数组）。核对模型、纹理、显示参数表与口型组。关闭嘴部、下颌和不需要的自动驱动，核对参数在屏幕上的真实结果。

先按[连续表演](png-performance.md#先排连续表演再绑定眼睛)决定是否动眼。`quiet` 是多通道测试片，不能按镜循环套用。保持时不排眼球和眼睑事件，同时检查复合动作里夹带的眼球轨，关掉播放器自动眨眼和跟随鼠标。眨眼、看向新目标可独立取舍，配乐出现重拍无需自动触发。

**固定唇形。** 不生成嘴、下颌、口型或嘴角的动作轨，禁止将其他参数映射到口部。新导出的模型入口排除 LipSync 组。播放器也要关闭自动对嘴，并检查原有物理、表情和自编变形有无误带嘴部。不要改源模型。

追视优先用 `gazeTargets`，示例见[单图分层](png-performance.md)。`target` 写实际落点，`frame` 是到达帧，`x,y` 为 [-1,1] 的目标偏移。`travelFrames` 最少 2 帧，默认约 0.115 秒。到达后保持至下一次转移，最后一帧保持，镜外复位。留出起动时间，禁止落点重叠、同一位置反复加点，或与同段眼球曲线叠加，包括带眼球轨的转头。跟随的头部另用不含眼球参数的曲线。

库中动作适合快速试拍。需要让抬眼、迟疑和回弹落在指定帧时，用 `parameterKeys`，可以单独用或和 events 同时用。键为动作库中的参数名。每项是 [片内帧号, 相对默认值的偏移]，从 [0,0] 起严格递增，最后回到 0。同轨叠加后查 manifest 的 clipped。要把目光保留到切点，给曲线留出片外复位时间，绑定只取入镜帧。下例按 24 fps 拍 72 帧，第 14 帧越过目标，回一点后停住，第 78 帧才复位。

```json
{"fps":24,"duration":3.25,"parameterKeys":{"ParamEyeBallX":[[0,0],[11,0],[14,0.9],[17,0.77],[72,0.77],[78,0]]}}
```

每个事件用 at 和 name，选填 duration、strength（0–2，默认 1）、direction（1 或 -1，只反转左右方向）。例如 `{"fps":30,"duration":3,"events":[{"name":"slow_blink","at":0.41},{"name":"nod","at":0.65,"strength":0.58}]}`。单动作至少占两个采样间隔且不能越界。动作定义中每个控制点为归一化时间与相对默认值的偏移。按[官方 motion3 格式](https://github.com/Live2D/CubismSpecs/blob/master/FileFormats/motion3.json.md)输出线性采样点，默认不循环，淡入淡出在曲线中完成。

| 意图 | 可用动作 |
| --- | --- |
| 眨眼与停顿 | blink、slow_blink、eyes_rest、lower_lids |
| 视线 | glance、look_down、look_up |
| 头颈 | nod、bow、tilt、turn、shake_head |
| 呼吸与身体 | breath、sway |
| 表情 | brow_lift |
| 头发备用曲线 | hair_sway、hair_settle |

优先让视线先到、头部跟上、发梢后停。眼睑重叠取闭合更多的一条，其余偏移相加再限制范围。clipped 非空时复查幅度。头发优先使用模型原有物理，模型模式按 physics3 的输出 ID 排除重叠曲线。完全由物理接管的头发动作用头部转动带动。检查播放器自动眨眼、呼吸、追视与淡入淡出，避免同参数重复驱动。没有已绑定的发束参数时，曲线无法创造发丝形变。

## 验收

先试眨眼、轻点头、头发回稳和一个组合。检查闭眼漏白、脸颊随动、发根锁定与末梢时差。先关运镜、关背景同帧对照，再恢复全层带声回看。输出透明序列时与影片帧率对齐，物理按固定步长顺序求值。区分已验证的文件、已核对的参数及实际看过的画面，按[动作验收](motion-review.md)记录。
