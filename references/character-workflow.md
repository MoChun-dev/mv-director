# 人物原画与表演

## 画谁，怎么画

- 沿用本片人设和画法。用户未指定其他方式时，用 Image 生成人物与关键姿势，程序负责分层、动效与合成。使用[提示词模板](../prompts/README.md)时逐张指定素材与用途，不自动带入附件。预设只用[画风文本](start.md#选定后)。
- 新作未定人物画风，先写本片人设，再按[默认画法](art-direction.md#默认画法参考)选一张光照匹配的参考，必要时两张。仅首张用，之后用本片通过的原画。按[角色母图](character-bible.md)判断是否补三视图。随包设定页范例只供设定页排版，其他任务不看、不传。
- 批量前先试最容易画偏的一对，按[画法对照](art-direction.md#跨镜对照在批量之前做)比较全图、灰度和同尺度局部。队列写入 artBible。用[单镜请求](production.md)核对 Image 实际收到的图和文字，缺指定画法图先补输入。新全身图用 proportions.py 等高对照。

## 出图前要决定什么

1. **姿势和动作**。按[原画用量](art-budget.md)登记 artUse 和 artBudget。区分[切入姿势与镜内动作](character-animation.md)，先排[注意力交接](direction.md#设计视线和停顿)、支点、接触和[跟随](animation-principles.md)。按[动作权限](motion-review.md#三级权限核验)，默认只动眼球、眼睑、独立发束和衣摆边缘。头颈、躯干、四肢和饰品须有可靠分层或绑定，缺层就停住、另画或交给镜头。禁对口型和整图局部变形。
2. **表情**。用意写在 `expression.intent`，给原画的 `visible` 只描述可见姿态。默认上下唇自然轻合，不露齿、不见口腔。微张也算张嘴，有剧情依据只留单张静态例外。`expression.mouth` 用 closed、open 或 hidden。图集逐格列出，运行 `node scripts/face-policy.cjs 计划.json`。出图后按实图写 `expression.observedMouth`，加 `--drawn` 跨批次按出场顺序复核，先修连续张嘴。
3. **目光和眨眼**。保持写 `expression.eyeBeats: []`，追视才填 gazeTargets。按[可见时段](png-performance.md#先排连续表演再绑定眼睛)运行 `.venv/bin/python scripts/blink_policy.py 计划.json`。同一角色跨镜累计眼睛可辨时间，每满 5 秒至少一次完整眨眼，最长空档 7 秒。为选中镜头备睁、半闭、闭眼差分。移眸不能代替眨眼。
4. **图层**。预留补底和遮挡，分层人物标 actorBacking，优先真透明，备选纯绿底。查[底色和边缘](png-performance.md#人物底色与透明边缘)。GPT 动漫插画入片前按[去噪](denoise.md)保留原图，比较首张再批量。用户指定跳过就遵从。缺生成或处理能力时说明缺口，只完成可做的部分。

## 合成与复看

已有绑定用 [Live2D](live2d.md)，只有 PNG 用[局部驱动](png-performance.md)。保护嘴、肩线和衣缝，备料后运行 `node scripts/motion-policy.cjs 计划.json`。人物镜头写 characterIds 或 poseId。表演写 animated、performance 和 motionParts，含[跟随动作](png-performance.md#同一阵风不同的停点)。有意定格用 `animated:false` 和 stillReason，按[跨镜复核](sequence-checks.md)验收，不靠补眨眼过检。

自编渲染在 rig.frame 后立即调用 rig.observe，保持人物画布只读，运镜和特效另层合成。做[局部开关对照](local-motion.md)，按[人物终检](motion-review.md#人物成片终检)核对实演、眼神节奏和眨眼覆盖，处理 performance.blocking。原速听看，删去抢走情绪落点的次要动作。
