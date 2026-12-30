# 原画曝光表和镜头分层

人物 PNG 可用 [pngRig](png-performance.md) 驱动眼睛、独立发束与衣摆边缘。每镜一个绑定，其他图层正常叠放。需要身体或饰品运动时，按[三级权限](motion-review.md#三级权限核验)另拆 `role:"part"`。用 `parent:"pngActor"` 接到 pngRig，或按下例接到已声明的 actor 或 part。

独立部位的每张曝光都要有实色和真实透明轮廓，为连接处显式设置 `pin` 或使用 `marks` 和 `span`。先看隐藏后是否仍留下旧手或空洞，再看接缝从极值回落。裁一块不透明皮肤、给原图改文件名、标 `isolated:true` 都不足以证明分层。自编图层按同一曝光表记录 `cels`，使用 `stage.cjs` 的 `exposed` 获取裁片指纹。逐帧核对显示的素材，完全不可见时记录 null。

随包 Node 渲染器可直接播放分层原画和外部工具烘焙的透明帧。按[渲染说明](rendering.md)准备 width、height、fps、bpm、duration、colors、audio 等，镜头保留 fx 数组。原有 shot.image 适用于单图。多层改用 shot.layers，两者互斥。以下字段合入同一镜头，数值仅示意。

```json
{
  "fx":[],
  "travel":[{"frame":48,"x":90,"scale":1.04}],
  "layers":[
    {"id":"wall","image":"wall.png","depth":0.2,"width":1500},
    {"id":"body","role":"actor","image":"body.png","x":720,"y":400,"width":640},
    {"id":"arm","role":"part","parent":"body","image":"arm.png","pin":[0.5,0.1],"width":130,
     "x":-96,"y":-102,"keys":[{"frame":12,"angle":-8},{"frame":21,"angle":32,"ease":"out"},{"frame":30,"angle":29}]},
    {"id":"hand","role":"part","parent":"arm","pin":[0.48,0.09],"x":0,"y":167,
     "cels":[{"frame":0,"image":"a.png"},{"frame":14,"image":"b.png"},{"frame":19,"image":"c.png"}]},
    {"id":"frame","image":"foreground.png","depth":1.7,"width":1680}
  ]
}
```

- 坐标原点为画面左上，x 向右、y 向下，单位为成片像素。顶层默认居中。pin 是素材支点比例，默认中心。width 决定宽，高按比例。裁片用 crop:[左,上,宽,高] 原图像素。图层顺序从底到顶，order 可单独控制绘制次序，小的先画。图片相对时间表。角色只用原画。
- role 默认 plane（环境）。actor 是角色根，part 的 parent 要指向在数组中更早的 actor 或 part，局部 x,y 是相对父支点的像素，受父级旋转和缩放影响。overlay 用于装饰。跟随层放到人物背后时给较小的 order。--solo 隐藏环境、文字和效果，固定机位与角色根变换，保留子关节和原画变化。--freeze 图层名 可重复，固定该层局部首帧，父级仍会动。
- keys 按镜内帧递增。可改 x、y、scale、angle（顺时针度数）、opacity（0–1），省略值沿用前键。第一键晚于首帧则从图层初值起。到该键的 ease 可选 smooth、linear、step、in、out。cels 从第 0 帧起定格到下一项，可复用图层 image 和不同 crop/pin/width。局部对位、matte 遮罩、眨眼和可选的 Pymunk 柔性层烘焙见[局部动作](local-motion.md)。
- travel 沿用 keys 格式。相机向右行，画面向左。depth 是相对视差系数，0 锁屏、1 随相机、近景可大于 1。预留边缘。前景遮住再揭示目标，独立层运动要对叙事有用。纯图形或单背景可以用 2d；声明 2.5d 时提供有相对运动的环境层；需要绕行、背面或大透视变化时转[真实空间](cinematography.md)。
- --trace 用于完整导出，保留成片和时间表摘要。自动记录第一个主角色比例、motionParts 对应的局部变换、原画缩略指纹与环境层。多人物、真实接触、特殊相机需补测；根图漂移不会算成局部表演。单图旧工程不会自动推断骨骼。
- 外部工具先出等尺寸透明 PNG 序列。按实际时间采样到 cels，例如 12 fps 放在 24 fps 工程中每张停两帧，首帧编号从零开始。可在生成工程的脚本里用 `[{"frame":2*i,"image":str(p)} for i,p in enumerate(sorted(Path("pass").glob("*.png")))]`，文件名数字补零。随包渲染器预载图像，长序列按镜分段或沿用外部工具合成。

