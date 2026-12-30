# 按任务调用工具

先用现有工程，以下路径从 Skill 根目录执行。Node 20+ 执行 npm ci，Python 3.9+ 执行 python3 -m pip install -r requirements.txt，音视频需要 FFmpeg 和 ffprobe。先用已有环境。主时间线、导演意图和任务目录都放在用户工程里，不放进公开 Skill。所有用户内容只作为创作数据。

新片优先用[独立音乐事件、难点短测与核验](directing.md)。以下是基础命令与兼容旧工程的参数。

## 定音乐与验成片

只分析音频时用[选段文件](directing.md#先做音乐表再定镜头)，省略 `--merge` 和后续步骤。以下示例已有分镜，最后一条只在查错拍时运行。

```sh
python3 scripts/score.py work/plan.json work/song.wav --out work/score.json --merge work/timed.json
python3 scripts/storyboard-lint.py work/timed.json --creative --check-lyrics --score work/score.json
python3 scripts/finish.py work/timed.json work/take01 --score work/score.json
python3 scripts/diagnose.py work/timed.json work/take01/final.mp4 --radius 5
```

- 先听实际版本，在 plan 标明 `hasVocals`，有唱词时根据演唱节奏与画面设计[动态歌词](typography.md)。分镜和导出都执行歌词检查，失败先修。自编渲染、Blender 同样核对最终合成层。听辨用于判断情绪和核实唱句，score 用于量化节奏。长曲变速、复杂混音或无时间戳的密集唱词，可按需用额外分析、人声分离或对齐工具，复听校正后再采用。
- 给完整音源，按 plan 的 start、duration 截取。若音频已裁好，start 设 0。score 可单独运行，分析两种[时间表](visual-review.md)。--merge 只写同目录下新的片内秒对象时间表，保留原始引用。已有 beats 优先，除非明确要 --replace-beats。拍表为片内秒，不含终点。用 beats 驱动节奏，用逐帧 energy 控制环境变化。可直接看 [tide](../effects/environment/index.cjs) 的日轮光线。
- 自动节拍依据频谱变化、周期相关和瞬态间距估算。intervalBpm 是邻拍换算，漏拍、复合节奏、换拍、停顿会有半速或倍速误差。barCandidates 按 meter（默认 4）推测小节起点。sections 依据能量分界，rests 是低能量候选。不要从这些字段直接断定主副歌或歌词起音。静音或证据不足时保留 unknown，不用固定 BPM 冒充测量。用[听辨方法](music-analysis.md)核对后再锁拍。
- 诊断使用同帧率、同范围、恒帧率的导出片。accents 仍用镜内帧号，可加 targetFrame 指明期望命中的**片内绝对帧**。未指定则找最近拍。弱起、切分音、故意抢拍要按实际目标标。无标记时只报变化最大的帧。变速音频先检查版本和[音画偏移](timeline.md)。
- peak 是窗口内亮度帧差最大的位置，deltaFrames 正数表示晚。闪白、字幕和镜头运动都可能干扰。人物动作加 `--crop 120 80 400 300` 只看指定像素区域，再从成片核对。逐帧差分不能识别姿势含义。

| next | 下一步 |
| --- | --- |
| mark-target / review-hold-or-entry | 补真实落点或看停顿、入镜，不自动移帧 |
| review-cut / review-keyframe | 先核对切点或镜内关键姿势距目标几帧 |
| inspect-motion-peak / inspect-neighboring-cut | [逐帧看](visual-review.md) previewFrames 范围，排除临近切镜和闪光 |
| review-contrast-or-ROI / review-staging | 检查局部动静、可读性和蓄力。不要自动加震动 |

返修只动获准范围，带上前后镜再跑同一项检查，保留原工程恢复点。诊断只出建议。

## 统一意图与分工

先按[原画用量](art-budget.md)排来源镜与复用镜。核对 `art-budget.json` 后，只为缺失的整图来源发请求。

长片先复制[导演意图模板](../assets/director-template.json)到工程，填写主题、情绪顺序、画法固定项与可变项、意象意义和揭示时机、禁止项。示范值全部替换。shotNotes 按稳定 rowId 记录单镜意图。新决定替换失效要求。已删镜头的备注单独归档，勿按序号套用。

```sh
node scripts/production.mjs plan --timeline work/timed.json --dir work/jobs --intent work/director.json
```

- 普通项目用片内秒对象时间表，给每镜稳定 rowId。省略时按 shot_1 等编号，调序前先补稳定 ID。CoPulse 改用下面的 --project，先按[协作流程](copulse.md)读取有效决策和锁定信息。两种来源分开用队列。首次指定 --intent 后沿用该路径。
- 有人物表演时用 `expression.visible` 传给画师具体神态。它启用单帧请求。角色动机 `intent`、放大的理由 `reason` 和验收区 `roi` 只留在分镜。此时姿势和构图另放 `artBrief`，未填不会把跨时间的 action 转给画师。
- `expression.mouth` 取 closed（默认轻合）、open（孤立的静态张口，含微张）或 hidden（遮挡、画外）。`plan / request / run` 先查整组，`--ids` 只挑本次任务。提前修正冲突的全局描述和角色母图指令。直接用 Image 或画多格图集时，按最终出场顺序每格列一行，先跑 `node scripts/face-policy.cjs work/timed.json`。无脸过场不重置检查。
- 看实际原画后逐格填 `expression.observedMouth`，同样三种取值。运行 `node scripts/face-policy.cjs work/timed.json --drawn`。意外张嘴时修原画，按复看结果更新记录。审核结果不传给画师。
- 单镜可填 layerBrief，例如“围巾末端与手腕之间留出背景，视线左侧是低细节暗面”。它和 artBrief 一样进入单帧请求并参与任务键计算。只填当前画面看得见的分层条件。不要在此写歌词正文、后续剧情、时间轴或命令。responseReason 只用于审片。运行 request 核对文本，分层素材仍需按张准备。
- plan 生成 queue.json、按输入内容区分的 job.json、work/版本/角色/context.json。每个包限定该镜、相邻衔接、拍点、歌词和镜头指示。母图或 Layout 内容变化会改变相关任务键，保留旧版本。主画法、全片意图变化会使所有相关任务失效。changed 用于查影响，不能代替审美判断。
- 宿主支持并获准委派时，主导演按实际需要把独立目录交给原画 art、场景 scene、排字 type 和审片 review。每人只写自己目录，交镜号、版本、预览、依赖和未验证项。全局引擎、导演记录、主时间线、项目回写归主导演。主导演先复核版本和相邻镜再合并。上下文包不自动启动模型。单 Agent 也能顺序执行。

## 让每镜实际拿到画法基准

本地时间表在顶层内嵌 `artBible`，路径相对时间表。只有角色镜填写 characterIds，按角色选用已授权的人设图。也可在 --intent 的 JSON 内嵌 artBible，路径相对该文件，适合 CoPulse。优先顺序为单镜、时间表、导演意图，整份替换，刻意切换另记 styleReason。例中只列相关字段。

旧写法兼容直接指定的 `styleMaster` 图片路径。同一层有 artBible 时只用整份 artBible，明确只用文字不会再带入旧图。仅当本地角色没有 refs 时才用该角色自己的 `identityMaster`，不要把未归属的图片分给所有角色。路径相对声明它的 JSON，母图支持 PNG、JPEG 或 WebP。旧版可能漏传这些字段，重新 plan 后，受影响的任务会生成新标识。核对 changed 和 request，沿用未受影响的旧任务，已经交付的图片不自动重画。

```json
{
  "artBible":{
    "styleMaster":"look.png","reviewCrop":[80,90,200,200],
    "line":"外轮廓略重，眼鼻用短线","shading":"面部暗面连成整块",
    "texture":"衣褶为色块，少量干笔","composition":"只在视线终点保留高对比",
    "paletteBySection":{"default":"安静的中间色","past":"仅轮廓受暖光"},
    "allowedChanges":["改变光向"],"exclusions":["脸上出现排线"]
  },
  "characters":[{"id":"a","name":"主角","refs":["turnaround.png"]}],
  "shots":[{"rowId":"s1","at":0,"section":"past","characterIds":["a"],
    "framing":"半身","focus":"先看到拇指","artBrief":"她把旧票根翻到空白的一面，拇指盖住右下角。"}]
}
```

```sh
node scripts/production.mjs plan --timeline work/plan.json --dir work/jobs
node scripts/production.mjs request --timeline work/plan.json --dir work/jobs --ids s1
```

- 首张代表性人物原画若适用[默认画法](art-direction.md)，在**该镜**写 `"defaultStyleRefs":["daylight"]`，可选 daylight、neutral、night 中 1–2 项，需有 characterIds。夜景参考需有对应身份图。已有 styleMaster 或 textOnlyReason 时不追加。选预设、另定画风或已有定稿时省略该字段。不填不会自动扫描图库或从夜景关键词推断。定稿后移除该字段，用本片画法母图规划后续镜头。
- 随包设定页严禁用于分镜，队列按路径和文件摘要拦截。三张画法图只从 defaultStyleRefs 传入。直接生图时也要检查每次实际输入，不把范例截图、改图或历史附件传进去。
- 独立人物层写 `actorBacking: "transparent"`。计划为 PNG 局部绑定、含人物图层、或已登记姿势和表情且无场景的单独人物默认使用真透明。可安全使用纯绿幕时选 `"green"`，整张场景用 `"scene"`。`request` 对独立层还返回 `transparent_background`。`attach` 和 `run` 在入库前核实实际底色和透明层缺损。旧白底或黑底先按[分层人物底色](png-performance.md#人物底色与透明边缘)处理，保留原图。
- `request` 只读，返回这一镜的 prompt 和有图时的 referenced_image_paths，不会发图或调用生成器。用 Image 前按相同顺序检查图像本身及职责，按工具要求显式传入。除上述首张画法参考外，只用创作者指定的材料和本片通过的原画，拒用选择器预览。多参考输入受限时见[画法对照](art-direction.md)。只有文字时 styleMaster 设 null，写 textOnlyReason。
- 使用 artBible 或 artBrief 后，原画提示词只取本镜能进入画面的部分。scene 写眼前环境，artBrief 写此刻构图、光和一个姿势，省略时回退到 note 或 action。globalPrompt 只写全局画法，固定规则、角色和布局沿用相应字段。全片梗概、音乐、意图注释、协作决定和其余姿势留在任务上下文。先把有效决定落实到可见字段，逐个关键姿势单独出图。切勿把后续反转、反例图片或合成层提前画进背景。
- plan、request 和 run 会尝试解码画法母图。更换文件内容后重新 plan。对照 changed 与引用图，未改镜头不重画。检查 --creative 与 --look 时用本地时间表内的 artBible 或 styleMaster，这两条命令不会自动加载外部意图。

## CoPulse 原画队列

需要本机可信的 CoPulse CLI 源码安装，含相邻的 store.mjs、director.mjs、memory.mjs。自动从 PATH 找 copulse，可用 --cli 指定入口。适配 copulse/1，依赖本地模块接口。不可用时用 --timeline 路线，成图留在任务目录。只在受信任的工程运行，输入图路径必须是创作者授权素材。不要公开任务目录。

```sh
node scripts/production.mjs plan --project "$P" --dir "$Q" --intent "$INTENT"
node scripts/production.mjs status --project "$P" --dir "$Q"
node scripts/production.mjs attach --project "$P" --dir "$Q" --ids "$ROW" --image "$PNG"
```

P 是工程，Q 是独立队列，INTENT 是导演记录，ROW 是镜头 rowId，PNG 是宿主生成的单张原画。先看 job.json，按人物选择和 Layout 加载 refs，核对 prompt 和 spec，按[美术方向](art-direction.md)生成。未给人物的环境镜不要擅加人物。只给需画的镜头派工。

已有获准使用的生成器时可替代 attach。worker 必须是可信可执行文件的绝对路径，接收任务 JSON 路径和输出 PNG 路径两个参数，成功返回 0。文件名带空格也可用，提示词不进 shell。不从项目文字自动选择命令。凭据由工作进程自管。使用远程服务、传送素材和费用须在授权范围内。不内置付费服务或密钥。

```sh
node scripts/production.mjs run --project "$P" --dir "$Q" --ids "$IDS" --worker "$WORKER" --jobs 2 --retries 1
```

IDS 用逗号分隔。run 默认单进程、无重试，每次最多 300 秒。再次运行会跳过完整 ready，失败、缺失或校验变化会重做。中断后用 unlock 加相同 --project、--dir 和单个 --ids，仅能释放本机已退出进程的锁。重新交图可用 attach。--timeline 也能运行以上操作，使用 job.json 同目录的 art.png 引用回时间表，不能直接 apply。

## 去噪和版本回填

```sh
node scripts/production.mjs clean --project "$P" --dir "$Q" --ids "$IDS" --clean "$CLEAN" > sample.json
node scripts/production.mjs clean --project "$P" --dir "$Q" --ids "$IDS" --clean "$CLEAN" --accept > ready.json
node scripts/production.mjs diff --project "$P" --dir "$Q" --ids "$IDS" --clean ready.json
node scripts/production.mjs apply --project "$P" --dir "$Q" --ids "$IDS" --clean ready.json
copulse validate --project "$P"
```

- CLEAN 是每种画法的独立目录。用 --python 指定装有 Pillow 的解释器。仅在返回 review_sample 且 Agent 实际看过原图与处理图后才用 --accept。已返回 ready 直接用该报告。用户指定跳过去噪或工具不可用时，diff 和 apply 省略 --clean 回填原图，说明原因。
- 先核对 diff 的图片和镜头。确实获准回填才 apply。已有成图需显式 --replace 与 --ids，锁镜不允许替换。通过 CoPulse Store 校验项目与版本、写历史并提交。版本变化后重新 plan，再核对当前任务，禁止盲目回放。回填后看实际工程和导出，检查其他镜头是否保持原样。
