# 用时间表导演短片

先辨认一句真正改变情绪的声音和一个可以停住的地方。把最容易被逐字照搬的名词暂时拿掉，问角色此刻想做什么、为什么没做到、音乐发生变化后，观众会怎样重新理解开场的画面。叙事片可给物件建立因果，抽象片可让负形、方向、材质或色块关系发生变化。让同一段歌的两种候选想法各落成一幅具体构图，选删掉解释文字后仍读得懂的一种。用户已有方向时直接深化。

## 先做音乐表，再定镜头

记下音源版本和原曲区间，先听选段和两侧。初测只需 range.json，例如 `{"fps":24,"start":0,"duration":8}`。start 为原曲秒数，beats 用片内秒数。运行第一条即可，只有 `--merge` 才需要含分镜的片内时间表。

排镜后用[标准时间表](../assets/timeline-template.json)保存 plan.json，第一镜 at=0。出图前用第二条检查新作，`--creative` 已含 `--director`，旧片只诊断可改用后者。有词加 `--check-lyrics`。需要节奏图才跑第三条。以下 Python 可用 Skill 的 .venv/bin/python。

```sh
python scripts/score.py range.json song.wav --out score.json
python scripts/storyboard-lint.py plan.json --creative --check-lyrics --score score.json > plan-review.json
python scripts/cue-map.py plan.json song.wav map.png
```

先看报告开头的 `watchFirst`。按镜号核对漏标的人物表演，有具体难题再看[样片拆解](shot-examples.md)中对应的试剪建议。最多两条。只试值得比较的决定，不把样片设定和用词传入原画。分镜过程中 unresolved 允许待定。

将核实的 beats 写入 plan，允许自由拍和无鼓段。独立的 musicEvents 只记值得看见的声音，包括有意保持不动的地方。可以跨镜、同帧并列、整句只留一个重音。调整剪点后检查事件仍落在正确的画面上。旧镜头的 accents 仍兼容，同一件事只写一处。

```json
{
  "concept": "每当鼓声停下，角色就少遮住画面的一角",
  "musicEvents": [
    {"id":"pause","at":0.5,"sound":"鼓声抽走","via":"hold","event":"目光停住"},
    {"id":"release","at":1.5,"sound":"拨弦重音","via":"action","event":"指尖离开纸边","offsetFrames":-1},
    {"id":"word","at":1.5,"sound":"人声拉长","via":"type","event":"动词展开"}
  ]
}
```

at 用听到的片内秒，取最近帧，offsetFrames 只移动视觉结果，负数提前。via 选 action、scene、space、cut、light、type、hold。roi 可圈定成片像素 [左,上,宽,高]。读 direction.events 的 frame 与 targetFrame。纯切镜设计可写 cutOnlyReason。重复意象用同一 motif，逐镜用 state 记录变化。不要给同一意象改名来消除提醒。用 [production.mjs](production.md) 分工时，concept、姿势、支点、意象状态和音乐事件进入原画任务。

长片可用[导演意图](../assets/director-template.json)记录画幅、角色和限制。批量原画、换母图或续作按[制作工具](production.md)准备。

## 只给关键时刻标观众视角

构思见[从音乐到镜头](direction.md)。建立或重编多镜头时在同一时间表加入以下可选字段。先填写 musicEvents 的 event，只写观众能看到的事实。另用 read 记预期理解或身体感受。勿把意图当成观众已经看懂的证据。模式用 story、visual、performance，按主导手法选。以下仅演示字段。

```json
{
  "musicEvents": [
    {"at":0,"id":"wait","sound":"两次轻点","via":"action","event":"门边一只手敲了两下"},
    {"at":4,"id":"reply","sound":"应答处没有鼓","via":"hold","event":"镜头不动，手背在另一侧敲回了两下"}
  ],
  "treatment":{
    "mode":"story",
    "risk":"隔板两侧易误认成同一只手。反打前让两种袖口在缝隙里同框。",
    "steps":[
      {"cue":"wait","read":"以为在催人开门"},
      {"cue":"reply","recalls":"wait","read":"两人有一套不用说话的暗号"}
    ]
  }
}
```

步骤按放映顺序写。cue 引用一个 musicEvents.id，recalls 可指较早的步骤，表示在这一刻重新理解哪一幕。关键信息若只在指定镜头成立，加 rowId 防止挪剪点后落错镜。risk 写最可能的误读或焦点风险，测试见[盲看与画法对照](visual-review.md)。看报告 direction.audience，按实际落帧而非原始秒数核对每个声音、事实和推断。切进动作和观众认出结果往往相隔很多帧。把解读挂在结果出现的 cue 上，别把刚刚入画当成观众已经看懂。用 reviewFrame 指向实际能看清结果的片内绝对帧。无需给每拍加解释。

**先测整体，再测局部。** 先看全长粗剪有没有成立的转折和余韵，再用 direction.pilot 测接触、表演或最难剪点。自动窗口偏重动作风险，不负责替导演选戏。画风跨度另用[画法对照](art-direction.md)。三者不互相替代。只要求策划时止于画面事实和待验证项。

## 先排主动作

标准镜头仍用 role、framing、action、handoff、camera、sceneMode、sceneAction。全身原画看[等高对照](character-bible.md)，明确的动作极值用 peak，按位置接镜用 matchOut，见[动作验收](motion-review.md)。静帧或画面已经是动作的结果，填 animated:false 和 stillReason。镜内有表演，加下列对象。performance 自动提供 animated、keyPoses、motionParts，另设 motionParts 时应包含 lead 以及需要检查的跟随部位。名字与实测控制点或图层 id 一致。

```json
{
  "performance":{
    "mode":"cel","lead":["fingers"],"anchor":"手腕与纸角，固定机位",
    "keys":[[0,"指腹压住"],[8,"关节弯曲，纸角回弹"],[11,"指尖离开"],[16,"松开落稳"]],
    "roi":[345,220,360,240]
  }
}
```

- cel 用同一机位、同一支点、多个实际姿势。keys 是 [镜内帧,画面结果]。依据姿势清单准备原画，固定部分只画一次，补齐遮挡。大变化单独生成，优先用已通过的同镜原画局部编辑，避免靠多格拼图碰运气。闭合或回位允许复用。
- rig 用独立关节或已有绑定，测主部位相对角色的变换。连续动作看弧线和相位。接触另用 [contactFrames](motion-review.md)。微表演可按实际可见尺度设置 minTravelPx 并放大检查。
- snap 用有意跳姿，写 reason 说明音乐或喜剧时机。保留定格、突跳的风格空间。
- 镜头表演与状态分清。例如镜内从低头到抬头需要头颈变化，切入已经抬头的脸只需说明停留。眼睛与发束见[局部动作](local-motion.md)。

## 先看最难的几秒

手书默认人物与环境分开，内置工程看[图层与曝光表](stage.md)。默认关闭抖动和弹性缩放。视线交接时可对比弧线运镜和固定机位。先看[分镜墙](visual-review.md)，再按[跨镜检查](sequence-checks.md)安排短测，换机位后重测。

plan-review.json 的 direction.pilot 给出约四秒的片内范围。先检查 `watchFirst.pilotRequired`。有高风险表演时按[跨镜复核](sequence-checks.md)覆盖指定段，`pilotFrame` 不能跳过它。更难的转场可另测。先准备窗口内所需正式素材，再批量出图。自编或 Blender 按同一帧段做。

```sh
node scripts/export.cjs plan.json pilot.mp4 --pilot plan-review.json
node scripts/render.cjs plan.json acting.mp4 --pilot plan-review.json --solo
```

随包渲染用[分层与原画](stage.md)。只看角色能否读到动作，再听看原速合成。对脆弱部位做开关对照。若仍需字幕、粒子或闪光解释主动作，先修支点、姿势和节奏。镜头本就依赖文字或遮挡时，检验对应的主层。把返修前后同帧留下。

## 导出和核验

内置工程优先运行 `.venv/bin/python scripts/finish.py plan.json take01 --score score.json`。已得到同一版本和范围的检查结果就直接复用。以下是有原音、动态歌词和 pngRig 时的分步命令。没有 pngRig 时省去第三行和 --held-video。自编渲染在自己的流程里产生这几份文件，只用后面的检查命令。

```sh
node scripts/export.cjs plan.json cut.mp4 --trace motion.json
node scripts/render.cjs plan.json clean.mp4 --no-text
node scripts/render.cjs plan.json held.mp4 --freeze-png
python scripts/consistency-sheet.py plan.json cuts.png --video cut.mp4 --cuts
python scripts/storyboard-lint.py plan.json --creative --check-lyrics --score score.json --motion motion.json --acting-sheet faces.png --video cut.mp4 --pilot-video pilot.mp4 --audio song.wav --held-video held.mp4 --clean-video clean.mp4 --type-sheet lines.png --sheet proof.png > review.json
```

- 有人物先看 faces.png，按[表演记录](motion-review.md)核对实片。无人物省略 --acting-sheet。只诊断旧工程时保留 --director，可不传实测文件。
- 多镜头看 cuts.png，每行依次为前镜收束、前镜末帧、新镜首帧和新镜展开，前后各取约 0.2 秒。看视线、方向、形状和明暗在切点如何衔接。只拍单镜时省略 --cuts 命令。
- 无歌词省略 --clean-video 与 --type-sheet。有词看[逐句背景复核](typography.md)。无字对照保持相同剪辑、随机种子和层级，仅移除歌词。对照差异可提示遮挡、漏轨和清屏，不能认字或证明每个字都可读。screen.typeOverlaps 给出歌词与表演 roi 的重叠，未指定禁区时只供参考。可在镜头中加 keepClear:[左,上,宽,高] 标出必须避开的表演或焦点。原曲有意变速或重混时另核音频，不套原声对齐。
- 自编、Blender、动画插件都可提交同等证据，--video 不依赖内置渲染器。动作轨格式见[动作验收](motion-review.md)。没有曲线时如实保留未测项，不填计划值代替。轴线、动作合理性和美感看[成片验收](quality-control.md)。
- 先看 evidence，再看 notes。motion.observedBeats 给出镜内动作重音附近最近的换画或局部关节变化。相邻的移动不能证明语义命中，需对照实际姿势。--strict 在有审片提示时退出 1，输入错误退出 2。screen.regions 按约 480 像素长边检查帧差，peaks 保留接近最大变化的多个候选。亮度变化、遮挡都可能干扰，停帧不以帧差判错。--sheet 最多取 100 个代表帧。动作小、镜头长或有异常时另取原尺寸局部逐帧图。音轨波形、动作落点、文字可读性与审美判断分开交付。

### 按时间码看成片

--video 可加 `--page review.html`。默认引用本地视频，移动时保持相对路径。已传 --held-video 或 --clean-video 时可切换画面，保留成片声音。另加 `--compare-video 上一版.mp4` 可对照同尺寸、同帧率、同帧数的旧版，先核两版时间起点一致。暂停后用左右键定位，播放切换时允许解码追帧，精确验证仍用解码帧。短片加 `--embed-video` 可生成只内含主片 MP4 或 WebM 的单文件页面，不加入对照。浏览器本地打开，无需服务器。

审片后可再加 `--annotations notes.json`。例如 `[{"at":1.62,"title":"松开","note":"手已离开，纸边仍被手指遮住。核对层级。"}]`。at 是片内秒。人工笔记、分镜、歌词、计划中的音乐落点和自动提示各自显示。避免把工具提示当成已经确认的缺陷。
