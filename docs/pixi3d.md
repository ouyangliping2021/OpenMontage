# 用 PixiJS 3D 制作可重复采样的镜头

选择 `runtime: pixijs` 和 `pixijs_compose`。运行环境为 PixiJS 8、官方 `@pixi/3d` 和 WebGL 2。Auto 的阶段顺序、事件标记、相机、模拟、审看和交付命令见[动画制作流程](revideo.md)。下列原生三维控制只在 PixiJS 启用。Revideo 可继续使用原有的实体和色板回退。

## 先看资产，再编排动作

将获准使用的 glTF 2.0 文件及依赖放在项目的 `assets/` 内。在项目允许使用现有资产时执行以下命令。

```bash
python -m lib.production model-info film assets/robot.glb
python -m lib.production pixijs-schema art
python -m lib.production pixijs-schema choreography
python -m lib.production pixijs-schema layout
```

检查 `scenes`、`nodes`、`children`、`bones`、`clips`。用 `meshes[节点序号]` 查网格索引，再查 `morphs[网格索引]` 得到权重个数。引用的部件名需要唯一。无名节点和动作分别使用 `node_序号` 和 `anim_序号`。在 `art` 和 `blocking` 后，模型清单分别位于 `artifacts/04_art_design/<场景>/models.json` 和 `artifacts/05_layout_staging/<场景>/models.json`，包含内容哈希。浏览器在渲染时读取已校验的数据，禁止网络请求。

- 支持 GLB、glTF、相对路径的 BIN、PNG、JPEG、WebP 及嵌入缓冲区。外部文件与模型一起纳入项目授权、指纹和复审。导出时先解压 Draco、Meshopt、KTX2。额外的 glTF 扩展以当前 PixiJS 加载器支持为限。
- 单场景模型文件及外部依赖合计上限 96 MiB，静态贴图单边至多 4096 像素，合计 32 MP。优先在导出工具中统一轴向、枢轴、节点名和单位。
- 以 `depth_range` 建立共享的三维空间。工程采用世界像素和向下的 Y 轴。导入模型、节点姿态、挂点偏移保留 glTF 局部坐标，Y 向上，旋转以度计。`units` 将一个模型单位换成世界像素。`offset` 设定模型原点相对物件中心的像素偏移。
- 每个模型保留 `parts` 轮廓，供二维原画、动态分镜、相机规划、刚体碰撞体和粗略遮挡检查参考。尺寸应覆盖主要动作范围。最终关键帧、遮罩及输出由真实网格渲染。细杆、皮肤、透明边缘与绑定道具需要复核实际像素。关键帧的 `visibleBounds` 为对比度遮罩的像素范围，`native3d` 记录模型或挂接物的实际原点、投影和对焦距离。

## 按阶段填写

以下 YAML 是分阶段字段片段。物件名、动画名和事件名要对应自己的资产和已声明事件。

### 视觉导演

在 `direction.treatments.<场景>.style` 中设计灯光。时间以场景开始为零，有 `event` 时 `at` 为相对该事件边缘的偏移秒数。后续关键点继承未填写的值。关键点之间平滑插值。平行光和聚光灯可投影，点光源不投影。

```yaml
lighting:
  environment: studio
  lights:
    - kind: spot
      position: [200, -100, 460]
      target: [420, 220, 0]
      intensity: 180000
      shadows: true
      keys:
        - {event: grip, edge: start, at: 0, target: [550, 210, 35], color: "#ACDDFF"}
        - {at: 4.5, position: [480, -50, 320], intensity: 135000}
materials:
  ceramic:
    fill: "#0EBEAD"
    pbr:
      toon: {bands: 4, specular_size: 0.15, rim_power: 3, rim_intensity: 0.42}
      shader:
        color: "rgb + vec3(0.12,0.03,0.0) * u"
        displacement: "0.6 * sin(0.05 * p.x + 2.0 * t)"
        start: 0
        end: 1
```

Toon 使用分级明暗、高光和轮廓光。省略 `toon` 使用物理材质。着色器允许受限的 GLSL 算术表达式。局部顶点 `p`、秒数 `t`、从 start 到 end 的场景进度值 `u` 可在两阶段使用。`displacement` 是沿原点到顶点方向的标量，`color` 返回三通道颜色，可读取光照后的 `rgb`。表达式不接受任意脚本或完整着色器程序。使用小数常量，检查 GLSL 类型和渲染结果。

### 原画和模型

在 `art.<场景>.nodes` 中为模型指定场景、轴向和独立通道。缺省保留导入材质，`override_material: true` 统一使用首个代理部件的 PBR 或 Toon 材质。通道在片段混合后应用，可选 `linear`、`smooth`、`step`。通道值是局部绝对值。

```yaml
robot:
  depth: 0
  parts: [{kind: rect, material: ceramic, thickness: 80, position: [60, 105]}]
  model3d:
    asset: assets/robot.glb
    units: 120
    rotation: [0, 90, 0]
    channels:
      - node: Jaw
        bone: true
        property: rotation
        keys: [{at: 0, value: [0, 0, 0]}, {at: 2, value: [0, 0, 16]}]
      - node: Face
        property: weights
        keys: [{at: 0, value: [0, 1]}, {at: 1, value: [1, 0]}]
tool:
  depth: 30
  parts: [{kind: rect, material: ceramic, thickness: 12, position: [12, 30]}]
  socket3d:
    target: robot
    node: RightHand
    bone: true
    start: {event: grip, edge: start}
    end: {event: grip, edge: end}
    offset: [0, 0.05, 0]
    orient: true
    blend: 0.15
```

`socket3d` 在接触区间内跟随已求解的骨骼或节点。开始前和结束后用 `blend` 秒过渡到道具自身时间轴。预先设计靠近和放下的路径。它是渲染时的运动约束，不能驱动 Rapier 碰撞、嵌套挂接或自动求解抓取点。检查接触前、接触中、松开后和跨镜头的相对位置。

### Layout 与动作编排

在 `layout.<场景>.shots[]` 选定取景后加入景深与屏幕空间环境光遮蔽。焦点可用空间物件名或距相机的正数。切镜会重建本镜头的后处理。阴影和景深依赖深度写入，透明混合层可能缺少深度，二维前景在三维通道外合成。

```yaml
dof: {focus: robot, end_focus: tool, range: 54, falloff: 160, blur: 8, quality: high}
ssao: {samples: 12, radius: 24, intensity: 0.9, resolution: 0.5, bias: 0.4}
```

在 `choreography.<场景>.<事件>.move` 中指定内置动画或粒子。片段继承事件窗口。也可用 `model3d.clips[]` 给出场景内的 `start` 和 `duration`。首个片段的 `blend` 为零。后续片段可在开始后用指定秒数与前一个不同的片段混合。非循环片段在末端保持姿态。跳帧时从绑定姿态重采样。

```yaml
performance: {clip: Carry, offset: 0.1, speed: 1.0, loop: true, blend: 0.2}
gpu_particles:
  count: 24000
  colors: ["#FFB52C", "#FCF5B1"]
  seed: 27
  space: world
  duration: 0.45
  lifetime: 1.35
  velocity: [70, -80, 0]
  spread: [82, 34, 80]
  gravity: [0, 180, 0]
  turbulence: 8
  size: 4
  blend: add
```

每个发射器最多 100000 粒子。局部粒子场随发射物件中心平移，世界空间的一次性喷发按出生时的轨迹取原点。持续场使用 `continuous: true`，循环复用初始分布。粒子由 GPU 根据绝对时间解析求值，不逐帧积分，也不作为刚体。近距离半透明粒子请检查排序和遮挡。性能取决于分辨率、混合范围及设备。

## 验收示例

[观看《黑色素瘤的联合免疫治疗》成片](../examples/revideo/melanoma.mp4)（71 秒，中文旁白与字幕，含 8 个章节）

[黑色素瘤联合治疗机制示意](../examples/revideo/melanoma.py)用程序生成九个原始 GLB 模型。运行前按主文档安装 Python、Node、Chromium 与 FFmpeg。中文合成需要 libass 和 Noto Sans CJK SC。

```bash
python -m examples.revideo.melanoma ./study assets
python -m examples.revideo.melanoma ./study design
python -m examples.revideo.melanoma ./study stills --reuse-design
python -m examples.revideo.melanoma ./study master --reuse-design
python -m examples.revideo.melanoma_finish ./study ./melanoma.mp4
```

如需离线合成普通话旁白，可安装可选依赖 `sherpa-onnx`，并在最后一步追加 `--voice /path/to/vits-zh-hf-fanchen-C`。这会用本地语音模型生成并覆盖八个 WAV 文件。

默认最后一步读取 `study/0.wav` 至 `study/7.wav` 八段旁白。可用随片工程包中的录音，也可以按 [CUES](../examples/revideo/melanoma_finish.py) 重新录制。每章 `master` 目录保留镜头、时间轴、模型清单、编码后抽检和无字幕片段。修改 `study/6/design.json` 后，可用 `master 6 --reuse-design` 单独重渲第七章。省略 `--reuse-design` 会从脚本重新生成分镜并覆盖该章设计。例片使用公共编译器、WebGL 后端和编码证据检查，以独立脚本完成配音和字幕。正式 Auto 项目仍需完成各阶段审看。

影片展示术后辅助治疗的研究思路，分子造型、细胞尺度和时间均为示意，省略了其他激活信号及免疫逃逸途径。研究线索见 [KEYNOTE-942 论文](https://pubmed.ncbi.nlm.nih.gov/38246194/) 和 [INTerpath-001 登记](https://clinicaltrials.gov/study/NCT05933577)。不据此作个体用药建议。
