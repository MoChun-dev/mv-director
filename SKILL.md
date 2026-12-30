---
name: mv-director
description: 音乐 MV、歌词 PV、卡点手书的策划与制作。用于听歌选段、参考作品分析、分镜与动态排字、人物动画、样片渲染、审片查卡点、画风一致性与局部返修，以及 CoPulse 分镜交接、Blender 原工程续作。
---

# MV Director

按用户要的交付物选入口，只读当前步骤需要的章节。命令从 Skill 根目录执行。沿用已有素材和最新决定，只问影响下一步的缺项。只读任务不写工程或记忆，样片不扩成全曲。付费、发布和对外发送须有相应授权。

## 接手已有工作

- **CoPulse**。用户指定或当前目录有 `copulse/1` 工程时，按[协作说明](references/copulse.md)交接。已有工程先 `copulse resume`，按当前顺序找到稳定的 `rowId`，核对有效决定。查节奏用 timing，画风用 consistency，修改用 revision。先看 diff，获准写入才 apply。补丁格式见[局部修改与交回](references/copulse.md#局部修改与交回)。只交接分镜到此为止。
- **Blender**。按[制作与返修](references/blender.md)核对路径和场景。打开的草稿用 MCP 保存、备份、原位改，保存失败就停，禁用后台进程覆盖。操作问题看[使用指南](guides/blender.md)。
- **审片或返修**。按[验收](references/quality-control.md)核对意图、时间码与允许修改的范围。错拍先核音轨，再看[动作落点](references/beat-sync.md)，最大帧差未必是重音。跨镜对比看[视觉审片](references/visual-review.md)，局部运动看[动作核验](references/motion-review.md)。保留刻意的停顿、错拍和风格变化。修改前备份，另存预览并复查相邻剪点。
- **评测工作流**。按[对照试验](references/iteration.md)隔离盲测材料。只验证工具链可用[独立示例](examples/mini-demo/README.md)。讲解原理看[创作者指南](guides/README.md)。

## 创作到哪一步，就做到哪一步

1. **确定方向**。新作方向未定且未授权自由发挥时展示[四个入口](references/start.md)。方向明确就跳过。只分析参考作品看[参考拆解](references/style-analysis.md)。实际制作前工具仍未定才问是否用 Blender，用户委托选择时直接决定。
2. **听歌构思**。先听实际版本、选段和前后乐句。用一两句话把听到的变化和画面选择连起来。换版本或选段要重听。不能试听就先解决音源，歌词、波形不能代替听歌。开放创作按[导演构思](references/direction.md)试两种意义不同的处理，无词人声试一次声画反差。已有明确方案直接深化。
3. **选段与分镜**。按[时间轴](references/timeline.md)区分原曲和片内时间。只做[音乐分析](references/music-analysis.md)可直接给 `score.py` 片段范围，无需分镜。按[导演工作流](references/directing.md)把关键声音、[镜头](references/storyboard.md)和观众理解的变化连起来。Meme 手书看[预期与反应](references/meme-direction.md)。
4. **有唱词**。按[找词与对时](references/music-analysis.md#找词与对时)确认本版歌词，默认将[动态排字](references/typography.md)合成进成片。听不清先核实，不归为无词。纯器乐、无词哼唱不加词。用户指定无字、静态或局部修改时遵循约定。
5. **原画与制作**。预设只取[画风文本](references/styles.js)，不传预览图或自动附带最近图片。生成或修改人物先按[原画与表演](references/character-workflow.md)备料。除非用户另有指定，人物和关键姿势用 Image 生成，不用代码代画。默认闭唇，禁止连续张嘴、对口型和整图局部拉伸。按[制作工具](references/production.md)准备工程，[运镜](references/cinematography.md)服务于动作。程序动画可用[工程模板](assets/project-template/README.md)、[动效](effects/INDEX.md)和[渲染说明](references/rendering.md)。
6. **短测与交付**。先试最难一镜和相邻剪点。[跨镜检查](references/sequence-checks.md)标记 `pilotRequired` 时必须保留独立短测。按[导出和核验](references/directing.md#导出和核验)检查实际成片，原速有声复看。有词逐句比同版无字对照。交付文件、实际规格、来源和重建方式，分清实测、观感和未核实项。
