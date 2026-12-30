# MV Director · 音乐 MV 创作

一个帮助创作者把歌曲做成音乐 MV 或卡点手书的 Agent Skill。可以先做十几秒带声样片，确定画风和节奏，再按时间码逐镜返修。

[下载 Skill](https://github.com/MoChun-dev/mv-director/releases/latest/download/mv-director.zip) · [创作者指南](guides/README.md) · [卡点手书技巧](guides/beat-editing.md)

## 从分镜到成片

- [音乐分析与运动诊断](references/production.md)把实际拍点写进时间线，导出后检查动作变化和目标拍的距离。
- [样片导演拆解](references/shot-examples.md)按运镜、转场、排字、有限动画、群像叙事和画法切换选取，含原片时间链接。
- 有唱词时先[核词和对时](references/music-analysis.md)，自行设计动态排字，再用无字对照检查实际成片。支持用户指定的无字或静态版。
- 自编排字可直接接入工程。可选的 [Canvas 示例](examples/lyrics/README.md)支持中文分词、前后景和 Blender 可编辑文字轨。
- [人物 PNG 分层](references/png-performance.md)用 Live2D 曲线选择性驱动眼球、眼睑、独立发束和衣摆边缘。同一阵风下，发梢和布料可以先后回稳。按角色累计眼睛可见时长，逐次核对成片眨眼。`protect` 检查肩颈、腰线是否被误带。[人物裁片](references/png-performance.md#人物底色与透明边缘)优先真透明，可选绿幕，入库与合成时检查底色、针孔和残边。
- [三级动作权限](references/motion-review.md#三级权限核验)要求头颈、肩膀、躯干、手脚、饰品具有可靠分层。禁止动口型和直接对整张人物原画做局部像素拉伸。原画默认闭唇，微张也不连用。
- [原画队列与任务分工](references/production.md)支持普通时间表和可选的 [CoPulse 协作](references/copulse.md)。生成器由宿主或创作者提供，任务目录可以离线使用。

## 作品展示 · Floomin’ All Day — Nocturne

[![Floomin’ All Day 封面，点击下载 4K 原片](https://raw.githubusercontent.com/MoChun-dev/mv-director/main/docs/nocturne.jpg)](https://github.com/MoChun-dev/mv-director/releases/download/v0.1.1/Floomin-Nocturne-4K60.mp4)

**[下载 4K 原片（含声音）](https://github.com/MoChun-dev/mv-director/releases/download/v0.1.1/Floomin-Nocturne-4K60.mp4)** · 3840 × 2160 · 60 fps · 2 分 39 秒 · 522 MiB

> 画面含快速闪烁和明暗反转。音乐《Floomin’ All Day》由 Adrian van Sin 创作。展示视频、封面及音乐不在本仓库的 MIT 授权范围内。

我们从这支手书的制作中提炼了这个 Skill。可以从这三处看不同的节奏处理。

| 时间 | 看点 |
| --- | --- |
| 00:49 | 牌叠切开、展开成扇，再抽出黑桃 K，连续动作跨越多个重拍。 |
| 01:01 | 约会段切换到宽银幕剪影，放慢剪辑，让歌词和人物关系成为焦点。 |
| 02:05 | 用三张原画完成侧目，闭眼、睁眼和转头分别停留 26、24、26 帧。 |

## 快速开始

下载并解压，保留包含 `SKILL.md` 的整个 `mv-director` 目录。以 Codex 为例，将它放在项目的 `.agents/skills/` 下，开启新会话，附上有权使用的音频和角色素材，试试这段话。

> 用 $mv-director 做一段卡点手书，只做前奏和前四句。保留我上传的角色设定，主画风用赛璐璐，副歌加一点几何动效。人物少动，背景用代码做。交付带声音的样片和可编辑工程。

也可以只给一首歌，让 Agent 先提几个方向。已有明确想法时，直接描述镜头或提供参考作品。返修时可以说「只改 00:08 到 00:10，重拍时推近一次，其他镜头保持不变」。

## 想亲手调动作的节奏？

四个创作入口都可以选「用 Blender」。Agent 会在本机制作可编辑的分镜、音轨和动作。打开已有草稿时，先保存未存改动并备份，再在同一个工程里改。选「不用 Blender」可继续用原有流程。

> 用 $mv-director 继续改当前 Blender 草稿。保留我调过的推镜，只把回头提前 3 帧。把动作起点和停住的那一帧标出来，方便我接着调。

[创作者操作指南](guides/blender.md) · [Agent 返修步骤](references/blender.md) · [用静帧和音乐创建分镜工程](scripts/blender_board.py)

## 有参考片，怎么让 Agent 学到你喜欢的部分？

> 我喜欢这段视频里鼓点敲下去的一瞬间。只分析节奏和镜头，别沿用里面的角色和道具。请给出能核对的时间码，再选一个重拍，用我的素材试两种处理。

[参考作品分析](references/style-analysis.md) 会区分可观察的内容和试剪假设。只给截图时可分析线条与构图。提供带声片段，还可以比较声音、动作峰值与回稳的时差。

## 跑一个带声示例

在解压目录打开终端。安装 Node.js 20+、npm、FFmpeg 和 ffprobe 后执行下列命令。示例自行合成音乐，不需要准备音频、原画或 API 密钥。

```sh
npm ci
npm run demo
```

[![8 秒示例的镜头缩略图](examples/mini-demo/preview.jpg)](examples/mini-demo/README.md)

在 `build/demo-…/` 里打开 demo.mp4。编辑同目录的 timeline.json 可修改文字、切镜时间和效果。示例含短暂局部反色。

[3D 穿廊与 2D 潮汐练习](examples/tide/README.md) · [四秒起步工程](assets/project-template/README.md) · [动效索引](effects/INDEX.md) · [渲染与导出](references/rendering.md) · [提示词模板](prompts/README.md) · [原片镜头表](examples/floomin-all-day/README.md)

## 十种画风，可混搭

| 极简黑白 | 日系赛璐璐 | 涂鸦手绘 | 波普艺术 | 数字故障 |
|---|---|---|---|---|
| ![黑白](assets/previews/monochrome.jpg) | ![赛璐璐](assets/previews/cel.jpg) | ![手绘](assets/previews/doodle.jpg) | ![波普](assets/previews/pop.jpg) | ![故障](assets/previews/glitch.jpg) |
| **千禧复古** | **梦幻绘本** | **拼贴艺术** | **电影质感** | **几何动效** |
| ![千禧](assets/previews/y2k.jpg) | ![绘本](assets/previews/dreamy.jpg) | ![拼贴](assets/previews/collage.jpg) | ![电影](assets/previews/cinematic.jpg) | ![几何](assets/previews/motion.jpg) |

示意图只供选风格。创作时只采用选中的[画风提示词](references/styles.js)，角色、场景与配色可独立指定。客户端不支持内嵌选择器时，解压后用浏览器打开 `assets/chooser.html`，选好后将需求复制回对话。

未指定画风时，按光照给首张人物原画选用[日景、中性或夜景画法参考](references/art-direction.md)，后续沿用本片定稿。缺少角色图时按镜头需要[补画人设](references/character-bible.md)。随包三视图只示范设定页排版，禁止作为分镜输入。

## GPT 原画的本地去噪

独立安装 [gpt-anime-denoise](https://github.com/CXP-2024/gpt-anime-denoise) 后，MV Director 制作 GPT 二次元或插画素材时会在动画前调用它。每种画法先由 Agent 对照一张原画，确认线稿和质感后复用参数批量处理。原图保留，尺寸和透明通道自动核对。也可以要求跳过去噪。

[配置与使用](references/denoise.md) · [批处理脚本](scripts/prepare-art.py)。下载包不含第三方 Skill、模型或 PyTorch。没有安装时仍可使用原画完成制作。

## 画风连续性与审片

[角色设定](references/character-bible.md)和[画法](references/art-direction.md)分别记录。每个姿势从同一身份依据出发，换背景色或加强 [Meme 感](references/meme-direction.md)时保留人物画法。明确混搭时指定作用对象和段落。[动画制作](references/animation-principles.md)先看关键姿势与节奏，再处理次级运动。

[四个审片工具及命令](references/visual-review.md)共用原有时间表，支持分镜检查、节奏图、跨镜对照和逐帧局部放大。分镜检查能读片内秒和原曲秒两种时间表，提示重复姿势、意象、运镜和连续同景别。加 `--director` 还会核对[场景选择](references/cinematography.md)、空间揭示和[镜头冲击密度](references/beat-sync.md)。用[动静对照](references/visual-review.md#动静对照)并排看同帧的两种表演，逐镜决定保留哪些动作。脚本只检查标注和整理画面，动作自然度仍需看图和回放。

设计参考了 [Music Video Director](https://github.com/guigulaoshi/music-video-director-skill) 的意象与景别规划、[Musical MV Storyboard](https://github.com/huangserva/musical-mv-storyboard) 的镜头职责与衔接方法，以及 [Ayatsuri 2D](https://github.com/Ayatsuri2D/ayatsuri_2d/blob/main/docs/physics.md) 的发束约束思路。无需安装这些项目。

## 运行条件与测试范围

- 策划、分镜与返修指引可直接阅读。内嵌选择器构建需要 Node.js，本地浏览器版可直接打开。
- Blender 可选。操作打开的草稿需要已连接的 Blender MCP 或其他可操作当前会话的接口。独立新建工程可直接调用本机 Blender。随包脚本在 macOS Blender 5.2.2 LTS 后台实测。
- 审片图另用 Pillow，已列入 requirements.txt。用 `python -m unittest discover -s tests` 测试审片，`npm test` 测试渲染与链接。
- 可选工具 `scripts/mv.py` 需要 Python 3.9+、NumPy、FFmpeg 和 ffprobe。在 Python 虚拟环境中运行 `python -m pip install -r requirements.txt` 安装分析依赖。支持检测候选瞬态、计算镜头帧数、为已有画面轨混音并抽查音轨偏移。
- 随包渲染器支持静帧、程序图形、单帧预览、片段与整段导出。原画生成和复杂人物绑定需另备工具。下载包不含《Floomin’ All Day》的歌曲、人物原画、原片或完整工程。
- 首版用已有工程试跑了 13.92 秒带声样片，验证了跨段截取、局部返修与音轨检查。不同客户端的交互方式和从零创作的效果仍需实际验证。

## 许可证

[MIT License](LICENSE) © 2026 MoChun-dev
