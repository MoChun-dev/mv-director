# 四秒空白工程

复制整个目录，保留 timeline.json。先从 Skill 根目录试渲染，路径按副本实际位置调整。

```sh
node scripts/render.cjs assets/project-template/timeline.json build/start.mp4
```

把透明底人物图 actor.png 放在 JSON 旁边，在第一镜保留原有导演标注并合入以下字段。人物身后会有独立运动的雨幕。

```json
{"at":0, "image":"actor.png", "poseId":"wait", "bgFx":["rain"], "fx":[], "camera":"固定", "action":"望向窗外", "motif":"雨", "sceneAction":"窗外雨线斜落", "handoff":"雨落到水面"}
```

要配乐，在顶层增加 `"audio": "song.wav",` 并把歌放在同目录，改用 export.cjs。详细见[渲染说明](../../references/rendering.md)。
