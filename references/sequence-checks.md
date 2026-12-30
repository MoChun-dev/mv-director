# 跨镜表演、落点与短测

新片用 `finish.py` 或下列分步验收。`--director` 保留给旧片诊断。人物分镜先用 `python scripts/blink_policy.py plan.json` 排[跨镜眨眼](png-performance.md#先排连续表演再绑定眼睛)。`--creative` 的初排和终检都核对眼睑和人物裁片。镜号从 1 起，帧号从 0 起，片段右端不含。

```sh
python scripts/storyboard-lint.py plan.json --creative --check-lyrics > draft.json
node scripts/export.cjs plan.json pilot.mp4 --pilot draft.json
python scripts/storyboard-lint.py plan.json --creative --pilot-video pilot.mp4 > rehearsal.json
# 原速看过短测再渲染整片，保留实际动作记录
python scripts/storyboard-lint.py plan.json --creative --check-lyrics --video movie.mp4 --audio song.wav --motion motion.json --pilot-video pilot.mp4 --page review.html > review.json
```

- 按 [终检](motion-review.md) 补冻结、无字等对照。内置 `finish.py` 自动先渲染指定短测，再渲染整片，终检未通过的输出保留为 candidate.mp4。自编按 `direction.pilot.first/end` 使用全片时间，含原音起点。无声用 render.cjs 并去掉 --audio。
- `watchFirst.pilotRequired` 为真时，缺独立短测或不匹配会失败。优先找密集换姿、支撑交接、接触与复杂表演，通常约四秒。`pilotFrame` 不能改投空镜。终检核帧率、帧数、缩小后逐帧亮度与音轨窗口。程序无法证明人看过或判断美感。换机位、动作或文字后重测。
- 锁定 `characterIds`，道具用 `subjectType:"object"`。同一人至少三镜全部定格（含空镜间隔），或连续三镜以上定格，触发 `allHeld`。优先试一处有动机的局部变化，比较原速。单个停顿不强求动作。确需保持则顶层 `holdDesigns` 逐条写 `{"actor":"主角","shots":[2,3,4],"intent":"冻结反应","alternative":"试过抬眼会提前揭底"}`，只放行初排。

同一个角色至少三镜、全部定格时还会触发 `noActorPerformance`，不能用导演自己的复核说明放行。用户明确要求该角色全程定格时，在对应 `holdDesigns` 项的 `userStillBrief` 记录用户原要求，仍核对短测与终检。局部定格仍可按原流程保留。只做镜头、文字、换画法或环境运动不能替代已经承诺的人物表演。

## 连续动作

同一角色相邻全身镜标 `fullBody:true` 或写明确全景景别。其他连续换姿用相同非空 `actionGroup`。从 `sequence.marksNeeded` 查待测切点。

内置 actor 层、对应 cel 或 pngRig 的 rigPlacement 用 `subject` 对应角色，在裁切后原画像素内标 `"landmarks":{"head":[123,47,53],"foot":[132,410],"support":"left"}`。分别为头中心与宽度、支点、支撑脚身份（腾空用 air）。每张换姿单独量。渲染器按实际父层和机位投影。外部合成记录 `shots["2"].stageMarks`，或传 `--stage-marks marks.json`，格式如下。

```json
{"planSha256":"…","videoSha256":"…","shots":{
  "2":{"主角":{"out":{"head":[630,205,77],"foot":[620,683],"support":"left"}}},
  "3":{"主角":{"in":{"head":[636,203,78],"foot":[622,683],"support":"left"}}}
}}
```

取切前末帧和切后首帧的成片像素。程序不识别骨骼。头横移超过画宽 14%、纵移超过画高 18%、头宽任一方向超过 1.35 倍、同一支脚偏移超过对应边 8% 时拦下复看。先查锚点、漏掉的中间姿势、机位和透视。阈值只触发复核。

有意定格或跳切须看过短测及切点后带 `--acting-review decisions.json` 重跑终检。填文件 SHA-256 字段 `planSha256`、`videoSha256`、`pilotSha256`，有动作轨或外部标记时另填 `motionSha256`、`marksSha256`。`decisions` 数组每项精确对应 issues 中的 `actor`、`shots`、`code`，写 `observed`（具体帧和所见）及 `reason`（保留理由）。只接受 allHeld、headJump、scaleJump、footSlip，不能豁免证据缺失或错误机位。

## 主姿势停留与换画法

`sequence.widePoses` 只比较同一人、单人全身镜、同一证据类型。定格或仅做 PNG 局部动画时，初排按计划镜长与 poseId 合并相邻同姿。终检对已绑定、带可见性及投影的透明单人 PNG 按素材和裁片合并。逐帧投影原画 alpha 大于 32 的外框，四角都在画内才记入 projectedBase。前景遮挡、动态衣角和人物是否真的画全仍要看图。缺可用投影或透明外框时保留 plan 标签，换姿动画、多人、模型与分层表演不套此估计。

同组至少三段，唯一最长段至少半秒且达到其余段中位数的两倍时，`watchFirst.widePose` 提供复看位置，审片页可定位。只触发试剪比较，不影响验收、短测选择或镜长。`styleSpans` 按显式主 style 与各镜计划列出偏离及回归，不根据像素猜画风。对照[样片 06](shot-examples.md#06-主姿势停住之后看什么)。
