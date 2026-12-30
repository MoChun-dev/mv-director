# 歌词与动态排字

先分清文字任务。观众需要读完整句时，固定基线和字幕区。只需要听见一个重读词时，可以把它当作构图主体。先按[找词与对时](music-analysis.md#找词与对时)取得并复核本版唱词，确认片内时间后再排字。

1. 按语义断行，为每句记进入、重音、退出时间。最复杂的字留在稳定段。测量实际字体，给标点、英文下伸部和平台遮挡留空间。
2. 同一镜最多安排一个主要阅读顺序。用字重、字宽或位置拉开主次。字的移动方向可承接人物视线。
3. 以手机尺寸原速读一遍，检查亮暗背景、电影黑边、歌词换行和缺字。读不完先减少入场时间。若画面本身已经很忙，保留底部字幕。
4. 交付记录字体名、可用字形和替代字体。示例 title 只支持单行系统字体。逐词、竖排或双语要单独排版并重看实帧。

有唱词（含说唱）默认写 `hasVocals: true`、`lyricMode: "dynamic"`。纯器乐、无词哼唱写 `hasVocals: false`。自编排字写 `typography.renderer: "custom"`，也可用[内置文字轨](../examples/lyrics/README.md)。导出时复查 `lyrics.repeatedRuns`，同版式有明确用途就保留。

## 先让文字参与一次剪辑

- 先标出听感发生变化的那个词。阅读句让眼睛少走路，构图句让观众在重音到来时看向特定位置。把文字需要的空间写进相应镜头的 artBrief 或 layerBrief，只描述留白与明暗，不把歌词画进原画。跨切的句子要在两镜都成立。
- 选一个能检验想法的乐句，固定原画、机位、音频和时长，先排稳定阅读版，再试一次不同的揭示顺序。例，如果人声在否定词前换气，让上半句先在视线落点站稳，换气结束再在另一处留白揭示后半句。用 tokens、onsets、blocks 或 focus 实现，无法核实词级时间就按乐句整体处理。留屏可用 drift、breathe 等承接音乐，也可全程停稳。
- 两版用实际合成的小屏尺寸听看，比较首次读完的时刻、重音落点和人物表演是否受遮挡。尤其看运动前景穿过文字的中间帧。读不清时调整留白或时机。若统一排版更好，保留它并记下具体依据。明确要求固定版式或局部返修时不扩展范围。
- 核对最终渲染入口和成片。导出的字轨或单独生成的预览都不能证明动效已经入片。

## 从试听到交付

- 在时间表顶层写 `hasVocals`，按片段内是否有唱词填布尔值。有唱词必须使用 `lyricMode: "dynamic"`。只有用户明确要求静态字幕或无字时才设 `"static"` 或 `"off"`。无词段不编词。保留旧工程或制作纯画面中间层时，不要误改最终时间表。
- 用 `lyrics` 的 [片内秒, 文字] 行做句级动画，或用 `typography.cues` 逐句指定版式、进退场和卡点。后者覆盖前者，空数组也会覆盖。自定义原曲秒数组工程按[时间基准](visual-review.md)填写 lyrics，转标准时间表后再交随包渲染器。cues 始终用片内秒。
- 主歌优先稳定排版和短入场，副歌在唱腔重音处改变关键词的大小、颜色或出现时间。长句以阅读为主。短句可按留白排成上下两层，或让两个词从相反方向靠拢。用一两处变化服务整段情绪，避免每句换特效。没有可靠词级时间就用句级进退场。中途停唱时加清屏行或明确 end。
- 分镜及最终导出前跑 `python3 scripts/storyboard-lint.py 时间表 --director --check-lyrics`。按 `lyrics.lines` 逐句看覆盖镜号与入出帧（末帧不含）。对照听过的句表找缺失和跨镜。
- 自行设计和渲染时，设 `"typography":{"renderer":"custom"}`，仍提供 lyrics 或 cues。可直接在工程里绘制，无需导出中间字轨。检查仅核对时间表，报告 `motion: "unverified"`。逐句看最终文件才能判断文字是否动起来、时机和阅读顺序是否合适。
- 导出后用同机位同时间的无字版，加 --video、--clean-video 和 --type-sheet 做[成片复核](quality-control.md)。当 --check-lyrics 与 --video 同用时，动态歌词缺对照或任一句可见差异不足将返回非零状态，按报告核查并修复。帧差不能证明字义与演唱匹配，仍须检查漏句、入退场、重音和遮挡。禁止用 --no-text 或 --solo 对照版交付有词成片。

最小示例（合入标准时间表，示意文字与时间需换成本曲内容）

```json
{
  "hasVocals": true,
  "lyrics": [[0.2, "纸船靠岸"], [1.8, ""]],
  "typography": {"x": 0.5, "y": 0.8, "enter": "glide", "hold": "breathe", "amount": 0.35, "exit": "fade"}
}
```

## 可选的 Canvas 文字轨

随包渲染器使用 [Canvas 文字轨](../scripts/lyrics.cjs)，可参考[中文例片及 Blender 导入](../examples/lyrics/README.md)。内置路径的 renderer 为 canvas，旧计划省略该字段时按此处理。动态模式的 `lyrics.trackAudit` 只反映按输出帧率采样的文字变换，没有画幅时用 1280×720 试算。自编排字不使用该报告。避免 title 与歌词重复。

- 简单用法是在标准时间线顶层添加 `"typography":{"enter":"glide","exit":"fade"}`，沿用 lyrics 的片内秒和原文字。下一行起点即本行结束，末行到片尾。空字符串清屏。逐词控制时用 typography.cues 覆盖，每项必须有 at、end、text。
- enter 支持 glide / cut / pop / drop / spin / type / blur，hold 支持 still / wave / breathe / drift，exit 支持 fade / cut / shrink / scatter / blur。amount 用 0–1 控制留屏动效。未指定时默认 glide / still / fade，入场后停稳。inDur、outDur 用秒，相加不能超过该句长度。只有需要强调的字使用强动效。
- 默认按字素拆分。中文按语义指定 tokens，拼回必须等于原句。onsets 与 tokens 一一对应，用片内秒限定最早出现时间。要在精确起音立刻出现，enter 用 cut。无词级时间时只做句级动画，不虚构对齐结果。
- layer 选 back 在透明人物后，front 在画面前。x、y 从左上角按画幅比例，size 以短边为单位，color 和 outline 用六位色值。竖屏会重算宽度与默认基线，主动重新断句。字体、字形、遮挡与描边需在目标画幅实测。

## 词组焦点

把整句按意义分组，先读出哪一个词改变语义，再决定是否突出。阅读句留稳定基线；角色动作与歌词共用同一个动词时，让词组在动作结果处出现；构图句可利用表演留出的负形。不要按末字位置自动套色。重复句允许沿用位置，换强调对象或刻意留白。

```json
{"text":"别回头了","tokens":["别","回头","了"],"at":2,"end":4,"onsets":[2,2.4,3.2],
 "focus":{"index":1,"color":"#ffc46e","scale":1.25,"at":2.5},"tracking":0.08,"weight":"normal"}
```

focus.index 从 0 起，只能配明确 tokens。为焦点预留最大宽度，at 是片内秒，指定时在该时刻起平滑放大，未指定时维持字号差。weight 使用画布支持的字重，tracking 以字号为单位；vertical:true 在一列中直立逐字排列，此时每个 token 只用一个字素。字轨导出保留焦点颜色、位置、缩放，Blender 仍要核对字体文件和字重。完整导出后用[无字对照](directing.md)看差异并逐句验字。


## 逐词构图与实帧复查

一行需要跟读时沿用默认排版。让个别词响应画面时，可在 cue 中按词给 blocks。每项为 [中心横移,中心纵移,倍率]，后面可加 [入场横移,入场纵移] 两个数。相对本句 x、y 锚点，位移用当前字号为单位，向右下为正。与 vertical 互斥。词组大小仍乘 focus.scale，工具为最终字形留空间。glide 按各词 onsets 分别缓出，入场结束后回到固定位置。入场路径、旋转、字间重叠仍需看实际画面。

```json
{"at":1,"end":3,"text":"等风起","tokens":["等","风起"],"onsets":[1,1.7],
 "x":0.68,"y":0.48,"size":0.07,"enter":"glide","inDur":0.28,"exit":"fade",
 "blocks":[[-1.6,-0.8,0.8,0,0.3],[0.3,0.55,1.42,-0.5,0]]}
```

```sh
node scripts/lyrics.cjs plan.json words.json
python scripts/storyboard-lint.py plan.json --director --check-lyrics --video cut.mp4 --clean-video clean.mp4 --type-sheet lines.png
```

- 单独导文字轨只需画幅、帧率、时长和歌词配置。位置、缩放、角度、透明度按实际求值保存。外部编辑器需另核对字形、字重、描边和模糊。
- 使用内置文字轨时，--director 在 lyrics.repeatedRuns 列出连续至少四条可见歌词沿用同一版式和动效的区间。单改字距或入场时刻仍会列出。typeRepeat 提醒复看这些区间。有意统一可写 typography.consistencyReason，保留报告和审片页入口，免除该提示。四条仅是复看阈值，不用定期切换配方。typeTail 检查退场效果是否只在下镜残留几帧。保留真正有阅读动机的跨镜。
- lines.png 每行左边是读完整句的候选帧，右边是最应复查的背景帧，超过 50 句等距抽样。数据在 screen.lyricComparison。placement 按无字版的亮度、边缘密度与主字色寻邻近位置，避开 keepClear。shift 是建议增加的画幅比例 [横移,纵移]，只作比较，不会改文件。检查全句、切点和人物视线后再取舍。重叠歌词、彩色字、重描边和极淡文字可能测不准。遮挡到完全不可见时需另看 missingTextPixels。

