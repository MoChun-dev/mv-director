# 从人物 PNG 到镜内表演

已有角色 PNG、图集或透明分层，就在当前工程做。用随包 Live2D 动作曲线控制局部。按任务只读相应步骤。单张 PNG 可以做追视，具备独立轮廓时还可驱动发束、衣摆边缘。需要合眼再准备同角度闭眼稿。已有角色模型用[现成绑定](live2d.md)。创作者指定其他方法、纯换画或有意静止，沿用选择。

## 先确定这张脸要做什么

- 截取最有压力的一拍，区分“人在唱”“听到这句话”“人声是内心声”。先试两个意图相反的可见反应，如想让对方看见、想暂时瞒住。看眼睛、肩掌和视线目标。嘴角、下颌和唇形整镜固定，包括换气和高潮。蒙住脸仍能看出选择，才决定脸要再给多少。强声可以让一个动作停住。戏剧性可交给身体和构图。微张、露齿也按张口记，不能连用。
- 时间表每个有表情的镜头用 `expression.intent` 记意图，`expression.visible` 只写该张画上看得见的事实。用 `artBrief` 写姿势和构图。`production.mjs request` 传可见表演，省去内心独白、后续动作和节拍表。直接调用生图时也如此。需要明显宣泄时用 `expression.reason` 留下这次为何必须外露的依据。
- 去掉文案看生成结果，把嘴部放大到看得清牙齿，先描述目光、唇形和手势，再和相邻人脸及原定意图核对。按[原画队列](production.md)记录实图结果，不能照抄提示词。若原画已抢走高潮，在第一次合成前局部返修或换姿。不要指望抖动、调色或换动作参数修好表演。预算有限时，把最难镜的开闭眼稿放进同批图集，给每张相同尺寸、角度和支点。差分错位就重画局部，或把眨眼移到能对位且清晰可见的邻镜。

## 三档眼睑与画面边缘

- 先在同机位比较无泪和外露表情。检查脸、视线和动作是否讲同一件事。多出来的泪痕如果已经画死在母图里，先修底图。确需出现时确定积聚、落下或停住的时刻，不能整镜挂着一条没有来由的泪线。
- 近景眨眼优先准备同一光线的睁、半闭、闭三稿。按眼角旁两个稳定点对齐，检查睫毛弧线和虹膜遮挡。只在 `eyes[].lidMatte` 内替换，绕开发丝和眉毛，嘴与肩另设保护框。逐帧翻看闭合前后，形状跳动时修稿或调裁片，不拉脸、不混出双睫毛。先留一份原速无动作对照。
- 在 PNG 绑定顶层给 `image`、`half`、`closed`，图集另填同尺寸 `crop`、`halfCrop`、`closedCrop`。三稿模式由 `ParamEyeLOpen` 或 `ParamEyeROpen` 采样。开度不低于 0.75 用睁眼，不高于 0.25 用闭眼，其余用半闭。用 `parameterKeys` 排真实曝光，例如 `[[0,0],[6,0],[7,-0.5],[8,-1],[9,-1],[10,-0.5],[11,-0.5],[12,0]]`。时长按戏和实际帧率调整。三稿不叠 `edge`。同镜先眨眼后追视时，在相应眼睛写 `gazeAfterBlink:true` 并绑定 `gaze`，半闭和闭眼期间虹膜位移必须为零。重新睁眼后再移眸。连续追视用下文双稿绑定。
- 终检查看 `screen.heldComparison[].face` 里的 `half`、`lids`、`strands`。它们分别在半闭帧、闭眼帧及发束遮罩内比较投影后的差异。头发有变化不能证明眨眼。若警报涉及遮挡、压缩或取景，回看原片和同帧冻结版，另查编码前保护区。不能靠下调阈值放行。

## 人物底色与透明边缘

1. 独立人物层指定 `actorBacking: "transparent"`，直接生图传 `transparent_background: true`。只有衣物、眼睛和发丝都能与纯绿分离时才用 `"green"` 和均匀 `#00ff00` 底。场景整图用 `"scene"`，无需抠图。先检查**本次未锐化原图**的透明通道和底色。不要从文件名、截图、提示词或前一次生成推断。
2. 真透明直接使用。已有绿底可在绑定里用 `key: "green"` 和同尺寸未锐化的 `matteSource`。另一种做法是在合成前运行 `node scripts/cutout.cjs 原图.png 新目录 [设置.json]`。输出 `actor.png`、深浅及红底的 `contrast.png`、含源文件摘要和检查值的 `report.json`。产出的透明图不再加 `key`。
3. 白底、黑底只供已有素材显式修复。白纸线稿用 `"mode":"white"`，有青或珊瑚色边光的黑底用 `"mode":"black"`。先给眼白、手指、肩线或深衣画 `keep` 保护区。白纸用连通纸面、细线边界和颜色还原，发隙内确认为背景的残块可加 `gaps` 种子点。不要用整页亮度阈值挖走高光。遇到衣物与背景同色且无轮廓，回到透明原画或单独补层。

设置示例。`crop` 是图集原坐标，`keep` 和 `gaps` 均为裁片内坐标。可省略不用的项。白底或绿底的 `clean` 可指定相对设置文件、同版同尺寸的去噪图，原图决定轮廓。

```json
{"mode":"white","crop":[0,0,800,600],"keep":[[[336,142],[432,142],[432,194],[336,194]]],"gaps":[[518,350]]}
```

`--creative` 的 `cutouts` 核对登记在 `pngRig`、`image`、本地 PNG `source` 及人物图层的实际裁片。`cutoutBacking` 和 `cutoutDamage` 拦下错底和密集针孔或孤点。`cutoutRim` 提示亮边与绿边。疑似针孔按中心透明度通道低于 128 且周围八个像素中至少七个不低于 220 统计。发丝缝也可能命中，别为清零填死发梢。放大看暗底、亮底、实际底色，再原速看亮度变化最大的地方。

## 先排连续表演再绑定眼睛

按同一人的 `characterIds` 连看前镜、当前镜和后镜。先看全段保留原画眼神的版本。找观众需要读懂的那一刻，再独立决定两件事。

| 画面要传达什么 | 选择 | 执行 |
| --- | --- | --- |
| 注意还在同一处，或下一张已经画出新眼线 | 保持 | `expression.eyeBeats: []`。不绑眼球或眼睑，可只动手、发束、道具，整人静止按 `stillReason` |
| 想让人看见发现、躲开、回望，或同一目标确实移位 | 移眸 | 写下前后落点与触发事件，`gazeTargets` 只填实际转移。跟随移动的物体时用两个可分辨的位置。到达后停留，不自动回中 |
| 强撑后松劲、犹豫、停下来再开口 | 试眨眼 | 有足够时间看清合眼和重开才保留。正要认出某物、手势高潮或歌词突现时，先试推迟或删去。只有眨眼时不绑 `gaze` |

单镜允许保持原画。按同一角色累加眼睛清晰的镜内时间，跨切镜、原画复用和换画法继续累计。每满 5 秒至少 1 次完整眨眼，首段、中段、尾段任一可见空档不超过 7 秒。相隔不到 0.8 秒的连眨只计一次。按角色反应选择动作，不用循环定时器。出图前运行 `.venv/bin/python scripts/blink_policy.py 时间表.json`，缺少事件时看 `candidateWindows` 给出的全片帧范围，错开新目标、字形出现和镜头遮挡。结合原声决定具体帧，预留睁眼到再睁眼的完整过程。

- 单人镜保持相同 `characterIds`。默认全镜可见。`expression.eyeVisibility` 用 `visible`，侧面只见一眼写 `visibleEyes: 1`，双眼同框写 `2`。背面、持续闭眼、出画、遮挡和眼睛过小分别用 `back`、`closed`、`offscreen`、`occluded`、`distant`，加 `eyeReason` 写明实图依据。半程只拍手可用 `"eyeWindows":[[0,48],[72,115]]` 和 `eyeReason`，从零起计镜内帧，右端不含。眨眼自身的合眼时间照常计入。
- 多人镜在 `expression.eyeActor` 写这组眼睑对应的角色 ID，其他角色用镜头的 `eyeViews` 按 ID 记录各自可见性。一次合眼不分摊给其他人。只有用户明确要求全程静帧才用[原有静帧约定](sequence-checks.md)。这些时间值是剪辑默认值，计划里可用 `blinkPolicy.secondsPerBlink` 和 `maxGapSeconds` 加密，放宽需在 `blinkPolicy.userBrief` 引用用户的明确要求。
- `--creative` 初排拦截漏排和长空档。终检在 `performance.blinkCoverage.actors` 比较 `planned`、`confirmed`、`minimum` 和 `longestGapSeconds`。缺眼睛可见性标记的旧镜见 `assumedVisible`，必须按实片核对。`screen.heldComparison[].face.blinkEvents` 给出每次睁、合、重开的实片帧。对位后逐眼检查可见差异，完整合眼至少 60 毫秒，不超过 0.6 秒。三档曝光还要在合眼前后都看得见半闭。缺帧、单侧漏画、被完全盖住、出画或只有移眸时都应返修。像素证据不能替代原速审美复看。

新计划在可辨眼神的镜头使用 `expression.eyeBeats`。以下是三个独立写法。`frame` 是镜内零基帧，移眸填到达帧，眨眼填完全合眼的中间帧。一个动作双眼合记。移眸的 `to` 和帧号沿用到 `gazeTargets`，眨眼通过 `events` 控制起点和时长。不要把动作说明送入原画提示词。

```json
[
  {"eyeBeats":[]},
  {"eyeBeats":[{"kind":"shift","frame":19,"from":"桌上的钥匙","to":"门口","why":"听见门把响，想看是谁来了"}]},
  {"eyeBeats":[{"kind":"blink","frame":34,"why":"认出熟人，终于松了口气"}]}
]
```

运行 `.venv/bin/python scripts/storyboard-lint.py work/plan.json --creative` 看计划。导出后看 `performance.eyeRhythm.shots` 的全片帧号。`plan` 是决定，`measured` 是 PNG 动作记录，`null` 表示没有相应证据。`other` 区分半闭、截断和长闭眼。`eyesEveryShot`、`eyeRestart`、`eyeOverlap`、`blinkAtCut` 和 `eyeTiming` 提醒回看，不能替你判断表演。非 PNG 表演按[成片复核](motion-review.md#人物成片终检)提供实际眼睑记录与冻结版。

## 做一镜再展开

只有现成图且无法补画时，拿同一拍试两种构图。一种让原表情只出现必要的时长，一种把焦点交给真正做选择的部位。对照前后两镜，确认观众能看懂这个动作。遮住脸时检查手与身体能否分辨，放大后复查发梢和文字是否还在画内。两种都读不懂就换姿势或剪点。

下列命令从 Skill 根目录运行。项目在 `work`，自行改路径。此处坐标仅示格式。在项目目录调用绝对路径脚本也可以。用 Skill 自带的 `.venv/bin/python` 跑依赖 NumPy 的检查。脚本不修改输入。

1. 在 `work/cues.json` 按听到的乐句写时间和力度。按需选[动作](../assets/live2d/actions.json)。保持视线且只动发束时用 `{"duration":3,"fps":24,"events":[{"name":"hair_sway","at":0.31,"duration":2.6}]}`，对应的 rig 只绑 `strands`。下例为同时测试多个通道。`events` 用秒，`gazeTargets` 用动作文件内的帧号。若多镜共用动作文件，将镜内到达帧加上 `startFrame`。

```json
{"duration":3,"fps":24,
 "gazeTargets":[{"frame":12,"x":0.68,"y":-0.23,"target":"拇指旁的线头"},
                {"frame":51,"x":0.13,"y":0.15,"target":"镜头外的同伴","travelFrames":4}],
 "events":[
 {"name":"hair_sway","at":0.31,"duration":2.6,"strength":0.85},
 {"name":"slow_blink","at":1.06,"duration":0.48}
]}
```

2. 在 `work/rig.json` 先填 `{"image":"open.png"}`，图集加 `crop:[x,y,w,h]`。先看坐标图，按实图填眼框与发束，再生成一张坐标图看黄框和黄线。蓝点是支点或睁眼睫毛，红点是发梢或闭眼睫毛。图集中的坐标从各自裁片左上算，不从整图算。现成的图层不需要重画。

```sh
python3 scripts/live2d.py --plan work/cues.json --out work/motion
node scripts/rig-guide.cjs work/rig.json work/guide.png
```

```json
{"image":"open.png","closed":"closed.png","motion":"motion/performance.motion3.json",
 "startFrame":0,"frames":72,"mouthBox":[60,90,24,9],"protect":{"shoulder":[101,117,31,20]},
 "eyes":[{"id":"eye","param":"ParamEyeLOpen","box":[50,44,47,33],
  "edge":[[53,59,65],[71,52,68],[93,58,65]],
  "gaze":{"x":"ParamEyeBallX","y":"ParamEyeBallY","travel":[4,-2],"roll":0,
          "disc":[72,60,7,8],"sclera":[62,61],"aperture":[[55,60],[72,55],[90,59],[74,67],[63,65]]}}],
 "strands":[{"id":"tip","param":"ParamHairSide","root":[140,50],"tip":[196,158],
  "matte":[[139,45],[213,65],[220,181],[170,182],[147,107]],"angle":11,"delay":0.08}]}
```

- 素材路径相对绑定文件。默认透明背景，纯绿幕才加 `"key":"green"`，去噪后边沿变色可加 `"matteSource":"raw.png"` 从同尺寸原图保留边缘。普通背景先拆层并补底。`closedCrop` 可取另一格同尺寸闭眼稿。重画偏移时先用[原画对位](local-motion.md)。
- `protect` 每项用裁片像素 `[x,y,w,h]` 圈住不能变形的清晰轮廓，如 `shoulder`、`collar`。保持眼神的镜头可用 `focus` 圈住眼睛供放大复看。坐标图用紫框标记。每帧在运镜前逐像素对比，局部处理后仍要一致。成片再看 `protected` 的跟踪帧数及 `reviewFrames`，核对后加切片、前景与裁切。真实会动的部位改用单独冻结发束的对照。
- 眼框贴着刘海时，`eyes[i].lidMatte` 用裁片坐标的多边形限定眼睑可动区。坐标图用粉色线标示。复看半闭帧和眼尾，前景发丝保持在原位。
- 一只可见眼一个框。`box` 含睁闭两态，避开另一眼和眉弓。`edge` 每点为 [x,睁眼上睫毛 y,闭眼睫毛 y]，从左到右。省略时两张曝光直接切换。有闭眼稿才给该眼 `param`。**仅一张 PNG 追视**时删 `closed`、眼的 `param` 和 `edge`，保留 `box` 与 `gaze`。
- 让角色看向本镜中的具体位置，先核对左右、远近和头部倾角。两眼共用方向和到达帧，远眼可缩短位移。`travel` 是参数为 1 时沿眼睛局部轴的像素位移，示例的 x 正值向右，y 正值向上。`roll` 是脸在画面中顺时针倾角，单位为度。只眨眼就删 `gaze`，不要填追视。
- `aperture` 沿眼白内缘画，避开睫毛、眼角和遮挡。必须另标 `disc:[中心x,中心y,横半径,纵半径,顺时针角度]`（角度可省），覆盖虹膜轮廓与高光。非椭圆画法可改用 `iris` 多边形。`sclera` 可指定同一裁片内一处不透明眼白。放大检查移开处是否留边、睫毛是否跟眼珠走。先改遮罩，再缩行程或补画。
- `mouthBox:[x,y,w,h]` 在原图裁片上圈完整唇线、两端嘴角和露出的牙齿，避开活动手掌、头发及眼框。画外或完全遮挡时填 `expression.observedMouth:"hidden"` 并省去框。开闭眼稿只取眼区，禁止更换嘴部。
- 一束自由端一个 `matte` 多边形，边缘尽量走透明处。`root` 是静止连接点，`tip` 落在发梢实色像素。`angle` 是满量程角度，`delay` 单位秒，`pinRadius` 可扩大固定区。先选轮廓干净、入镜的发束。靠肩或回卷的部分保持，避免同时截断多束。默认从身体后方经过，确认应遮挡才用 `order:"front"`。有遮挡先拆独立层，不能把手臂圈进来。仅当绿幕残边误连发梢与肩时才用 `freeEdge:[x,y,w,h]` 圈住假接缝。核对绿框没有覆盖真实发根。
- tip 落空或太靠近接缝时，先在图上核实仍是同一束，再改绑定。驱动读取 `live2d.py` 输出的线性非循环 motion3。眼睑接 `ParamEyeLOpen/ParamEyeROpen`，眼球接 `ParamEyeBallX/Y`，独立发束接 `ParamHairFront/Side/Back`，衣摆边缘接 `ParamHem`。头颈、肩膀、躯干、手脚、饰品需[可靠分层](motion-review.md#三级权限核验)或另画姿势切入。不要把文件中未绑定的参数计入成片。

## 同一阵风不同的停点

先看风从哪里来、人物在不在风里。按画面证据排一次起风、消力和停顿。`wind.keys` 是动作文件的 `[帧号, 风力]`，从第 0 帧开始，风力在 −1 到 1 之间。`tracks` 只填实际露出且绑定的通道，避免和其他事件、手写关键帧或模型物理重复驱动。没有风就不填。

```json
{"duration":3,"fps":24,"wind":{"keys":[[0,0],[12,0.8],[30,-0.1],[53,0]],"tracks":["ParamHairSide","ParamHem"]}}
```

驱动用不同阻尼和响应速度处理同一股风。头发先接力，较重衣料晚一点收。观察末端轨迹后再酌加 `delay`，无需强行错开固定帧数。相邻镜共用风时可用同一个动作文件，按 `startFrame` 延续惯性，避免切点复位。

在含 `strands` 的绑定中按下例加入 `hems` 和保护区。坐标仅示意，须按当前裁片重标。`motionParts` 同时记录发束 ID 和 `hem`。

```json
{"protect":{"waist":[466,938,124,57],"shoulder":[472,453,115,79]},
 "hems":[{"id":"hem","param":"ParamHem","root":[648,913],"tip":[845,900],
 "angle":-8.6,"pinRadius":18,"matte":[[630,841],[721,799],[807,812],[965,830],[950,1008],[680,1038],[652,1005],[630,946]]}]}
```

衣摆只取悬空的窄外缘，保留真实接缝，标 `protect.waist` 或 `protect.seam`，不用 `freeEdge`。驱动先从底图取出独立透明层再运动。整幅不透明底图、无透明轮廓或连着肩膀的大选区都要重新备料。用 `--freeze hem` 单查腰、口袋、手和发束。再只关发束，检查肩颈与衣边是否仍稳。

## 渲染与对照

内置渲染时，在下面的最小时间表基础上补本片时长、声音、歌词、镜头和表演。`pngRig` 相对时间表。不要同时写 `shot.image`。其他图层照常用 `layers`，`rigPlacement` 使用舞台坐标和等比宽度，亦支持 pin、keys、order。时间线有音频时成片用 `export.cjs`，无声动作测试用 `render.cjs`。

```json
{"width":640,"height":360,"fps":24,"bpm":100,"duration":3,"hasVocals":false,
 "colors":["#162135","#ffffff","#f0a070","#c4dff9"],
 "shots":[{"at":0,"fx":[],"pngRig":"rig.json","rigPlacement":{"x":320,"y":180,"width":360},
 "animated":true,"motionParts":["eye","tip"],"expression":{"visible":"目光落向画面右边，双唇轻合","mouth":"closed","observedMouth":"closed"}}]}
```

```sh
node scripts/face-proof.cjs work/plan.json work/eyes-and-lips.png
node scripts/face-policy.cjs work/plan.json --drawn
.venv/bin/python scripts/finish.py work/plan.json work/take01
```

先看 `eyes-and-lips.png`。横看原画、眼部变化和切出前，纵看最右列每张嘴。分镜号从 1 起，F 是镜内零基帧。这里看的是绑定，仍需对照实际成片。`finish.py` 也会自动输出 `faces.png`，超过 16 镜会分页。

上例是无声局部测试。正式片按试听结果填写 audio、hasVocals 和歌词。打开 `work/take01/review.html`，在同一帧轮换成片与冻结局部，检查眼线、发梢、保护区。换一版时用新目录，加 `--compare-video work/take01/final.mp4` 可同帧看上一版。文件与命令说明见[导出](rendering.md)。

自编渲染器用同一驱动。每镜初始化一次，逐帧取局部画布绘入实际成片。画布下帧复用，缓存时先复制。叠影、水面倒影共用本帧结果，避免重复求值。独立输出透明序列可运行 `node scripts/png-rig.cjs work/rig.json work/cels`。

```js
const {openRig} = require(skillRoot+'/scripts/png-rig.cjs')
const actor = await openRig(rigFile, fps, shotLengthFrames)
// 每镜一次。trace.shots 为对象，镜号从 1 起
const data = trace.shots[shotNumber] = {actorScale:[],cameraScale:[],pngVisible:[]}
// 以下放进渲染循环，f 从本镜 0 开始
const layer = actor.frame(f,{trace:data})
// 保持 layer 只读。这里假设无父级变换，x,y 位于屏幕左上角坐标系。
const show = x<width && y<height && x+w>0 && y+h>0
actor.observe(layer,data,show ? [w/actor.width,0,0,h/actor.height,x,y] : null)
data.pngVisible.push(show)
if (show) ctx.drawImage(layer,x,y,w,h)
data.actorScale.push(totalScale)
data.cameraScale.push(cameraScale)
```

`observe` 在 `frame` 后每帧调用一次。传入原画裁片到输出的真实仿射矩阵 `[a,b,c,d,e,f]`，含父级变换、旋转、缩放和二次裁切，整人不可见才传 null。画布指纹按帧记录。前景和特效在场景画布上另叠，禁止对整张人物画布追加局部像素拉伸。动画与冻结版使用相同机位、颜色和遮挡。

`trace` 需含 `fps, shots, planSha256, videoSha256`。带冻结版时也记录 `heldVideoSha256`，散列按最终文件字节计算。自编版本关闭单项用 `actor.frame(f,{freeze:["tip"]})`，不得同时记录正式曲线。内置版本可直接检查，在 `work/test.json` 用 `{"window":[0,72],"active":{"tip":[300,150,60,60]},"protect":{"face":[200,90,30,40]}}` 的格式填**输出画面**中的纹理区域，按本镜换坐标。每次只关一类动作。

```sh
.venv/bin/python scripts/local-proof.py work/test.json --plan work/plan.json --solo --freeze tip --sheet work/compare.png --strict
```

内置局部对照使用临时无损视频，减少压缩造成的假变化。自编渲染另做一份保留镜头、背景、歌词和随机种子，逐镜仅用 `actor.frame(f,{freeze:actor.parts})` 的对照。随[终检](motion-review.md#人物成片终检)传 `--held-video`，核对动作经过裁切和遮挡后是否还在。

固定角色与相机，复看[开关对照](local-motion.md)，发束看最大偏转和落回，眼睛看半闭与重开。再看实际剪辑的大图和 `--acting-sheet`，确认变化在画幅内、未被字和前景盖住。`expression.roi` 为成片像素 [x,y,w,h]，缺省取 keepClear 或全画面。抽帧给出变化线索，不给审美打分。
