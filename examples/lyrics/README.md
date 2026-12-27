# 潮汐来信 · 中文动态文字

从 Skill 根目录运行 npm ci，准备本地中文字体。默认查找 Hiragino Sans GB、Microsoft YaHei、Noto Sans CJK SC 或 Heiti SC，也可在 [timeline.json](timeline.json) 的 typography 里设 font 或相对工程的 fontFile。使用新输出路径。

```sh
mkdir -p build
node scripts/render.cjs examples/lyrics/timeline.json build/letters.mp4
node scripts/lyrics.cjs examples/lyrics/timeline.json build/glyphs.json
blender -b --factory-startup --app-template Video_Editing --python-exit-code 1 -P scripts/blender_type.py -- build/glyphs.json "$FONT_FILE" build/text.blend
```

第一行渲染命令生成 6 秒无声片。后两步可选，FONT_FILE 为本机可用的字体文件路径。独立 Blender 工程只含可编辑文字轨，每个字符或词一个条带。动画按帧烘焙，修改整体节奏可在时间表中调入场时长再导出。字体文件需自行保留。Blender 与 Canvas 的字体度量、字重和合成结果有差异，检查实际画面。

在已有 Blender 工程里，先按[备份流程](../../references/blender.md)保存和备份，加载 [blender_type.py](../../scripts/blender_type.py) 的 add(scene, data, font_path, first, front, back)。data 是 glyphs.json 读出的对象，first 是片段在场景中的起帧。默认后景文字从通道 3 排起，人物预留通道 11，前景文字从 12 起。按实际工程安排上下层，先检查通道和旧文字，避免重复导入。脚本不会自动保存已有工程。

动效使用 [JIZURA](../../vendor/jizura/README.md) 的选定动画配方。更多字段见[动态排字](../../references/typography.md)。
