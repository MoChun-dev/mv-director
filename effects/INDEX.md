# 可组合的画面效果

在 [timeline-template.json](../assets/timeline-template.json) 每镜的 fx 数组里填下列名称。先设置镜头运动，然后画 bgFx 背景、可选透明人物 image、fx 前景，最后做遮挡转场。bgFx 只用绘制层，禁用 push、hit、exit、enter。删去名称即可关闭。效果参数可在相应模块内调整。

| 分类 | 名称 | 适合的动作与限制 |
| --- | --- | --- |
| [镜头](camera/index.cjs) | push | 由快到慢推进到 115%，先给画面留出裁切余量 |
| [冲击](impact/index.cjs) | hit | 本镜首帧放大后快速衰减，适合一次重击 |
| [反色](flashback/index.cjs) | negative | 入镜前 0.1 秒局部反色，放在要反色的图层后 |
| [转场](transitions/index.cjs) | exit、enter | 前镜尾部合拢，后镜开头打开。共用强调色，各占约 0.28 秒 |
| [文字](typography/index.cjs) | title | 单行文字缓入，默认下方，center 为 true 时居中 |
| [粒子](particles/index.cjs) | dust | 按时间和固定索引生成浮尘，跳帧预览可重复 |
| [人物](character/index.cjs) | blink、wings | 双翼以翼根为支点，翼尖滞后。图形眼在本镜 0.84 秒左右闭合。独立绘制，不能自动识别角色眼睛 |
| [空间](geometry/index.cjs) | orbit、tunnel | 行星前后分层的椭圆轨道，或跟随节拍的方形纵深 |
| [环境](environment/index.cjs) | rain、ripples、tide | 斜雨、随拍扩散的波纹，或自带底色的[潮汐与日轮](../examples/tide/README.md) |

## 自己增加效果

在已有分类的 index.cjs 导出具名函数。新分类还需加入 [渲染入口](../scripts/render.cjs) 的模块列表。自定义模块必须是自己信任的本地代码。时间线只选择已注册名字。

```js
exports.line = (c, { w, unit, progress, colors }) => {
  c.fillStyle = colors[2]
  c.fillRect(-w / 2, 0, w * progress, 3 * unit)
}
```

坐标原点在画面中心，w、h 为像素尺寸，unit 为相对 1280×720 的等比缩放。t 从项目零点累计，local 从当前镜头累计，remaining 到本镜最后一帧，均为秒。progress 为镜内进度，范围左闭右开。beat 为相对拍表首拍的拍数，弱起可为负，phase 为拍内小数，localBeat 为从本镜首帧开始的拍数。shot 含本镜配置。每个普通图层单独保存和恢复画布状态。

改动后跑 npm test，检查同一时刻跳转和顺播的结果。导出方式见[渲染说明](../references/rendering.md)。
