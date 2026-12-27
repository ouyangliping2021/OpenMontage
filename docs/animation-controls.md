# PixiJS 动作与材质参数

制作命令见 [PixiJS Direct](direct.md)。下文讨论单场数据的各字段，时间使用场内秒数。

## 空间关系
- 在 `art` 为需要纵深或动态遮挡的场景设置 `depth_range: [-550, 550]`。它限制轴心深度。Z 正向指向初始观察者。实体用 `middle` 层，指定初始世界 `depth`，用带厚度的矩形或圆柱构建。平面背景和前景放在 `far` 与 `near`。镜头移动或物体交错时，实体按透视投影的面片深度遮挡。保留原平面分层的场景可省略范围。
- `reference` 指向另一个已设计对象。发生接触时与 `relation.target` 一致。空间场景的过程与反应都要指定 `expect`。左右、上下、前后分别用 left/right、up/down、forward/back 表示相对参照物的世界轴位移。closer/farther 检查两轴心间的距离变化。turn/resize 检查主体自身的角度或尺寸变化。检查比较首尾，轨迹中间的碰撞仍需审看。
- `depth_delta` 按动作缓动曲线改变深度。子物体继承父物体的纵深位移，脱离后保留脱离时的深度。接触检查使用两侧锚点的 XYZ，锚点在各自轴心的深度平面上。需由碰撞决定运动时，使用下方的刚体设置。
- 空间场景的自动机位对过程和反应要求 `view` 或事件已有的 `emphasis`，例如 align、contact、detail。自动调度会合并过短镜头并保护接触时刻。手动机位可用 `yaw` 水平绕拍、`pitch` 俯仰，单位为度。固定镜头用 `aim_depth` 指定瞄准深度，跟拍从目标取得深度。

### 刚体碰撞与 PBR

运行 `python -m examples.pixijs.prepare impact studio` 生成刚体碰撞样片。

#### 让碰撞决定动作

1. 在 `art.physics` 声明重力。每个场景只有一个物理世界。二维使用 `gravity: [0, 981]`，三维使用 `gravity: [0, 981, 0]` 并设置 `depth_range`。坐标沿用画布像素，Y 向下、Z 朝观众。默认 `pixels_per_meter: 100` 用于求解容差，速度和重力仍以像素和秒为单位。默认每秒 120 步，允许 30–480 步，默认每步 8 次求解迭代。每场最多 50 万个物件步。
2. 给中景中的碰撞物件设置 `nodes.<物件>.body`。固定地面用 `mode: fixed`，按已有动作轨道推动其他物件的推杆用 `mode: kinematic`，受力物件用 `mode: dynamic`。动态体可设置质量、摩擦、恢复系数、初速度、角速度、重力倍率、线性与角阻尼、连续碰撞检测和旋转锁。二维 `spin` 用度/秒，三维用 XYZ 三分量。三维 `planar: true` 只允许 XY 平移与绕 Z 转动。
3. 碰撞体默认是包围盒。可选 `shape: ball`、`capsule` 或三维 `cylinder`。复杂外形用 `colliders` 列出多个局部形状，也可用 `shape: hull` 加凸包顶点 `points`。尺寸是全长，球各轴等长，胶囊和柱体沿 Y 轴，`offset` 相对轴心，`angle` 绕 Z 轴，`weight` 用于分配质量。凹物体应拆成多个凸碰撞体。三维动态体的附属造型请放在同一节点的 `parts` 内。
4. 在 `choreography.<事件>.move` 给动态体设置瞬时冲量。冲量按质量乘像素/秒计，施力点偏移以世界轴相对物体轴心表示，在动作窗口开始后首个求解步施加。不要再给动态体手写位移、缩放、旋转或解析运动指令。通过 `impact_with` 将指定对象间在窗口内首次开始接触的时间绑定到事件的 `contact`，接触缺失时停止编译。可用该标记安排剪辑和已有音效。
5. 编译时自动运行 Rapier 2D 或 3D。检查场景目录的 `timing.json` 和实际片段，确认接触的起因与后果。

```yaml
# 分别摘自 impact 的 art 节点和 choreography 事件
body: {shape: ball, mass: 2.2, friction: 0.45, restitution: 0.12}
# launch 的 move
impulse: {vector: [520, 0, 0], offset: [0, -23, 0]}
# strike 的 move，主体是第一块骨牌
impact_with: ball
```

需要连接物体时，在 `physics.joints` 列出关节。每项通过 `a`、`b` 指定物件，`anchor_a`、`anchor_b` 用局部坐标。支持固定连接、铰链、滑轨、三维球铰、绳索和弹簧。滑轨和三维铰链需要局部 `axis`。滑轨限位用像素，铰链限位用度。绳索和弹簧需要 `length`，弹簧还需 `stiffness` 和 `damping`。连接两端默认互不碰撞，可以设置 `collide: true`。

```yaml
physics:
  gravity: [0, 981]
  joints:
    - {kind: revolute, a: support, b: arm, anchor_a: [0, 0], anchor_b: [0, -80], limits: [-45, 45]}
```

#### 给空间实体布光

在 `direction.treatments.<场景>.style` 声明材质和灯光。导入的 glTF 网格保留原材质。内建空间实体通过 `pbr` 启用物理着色。球体用 `kind: sphere`，以宽、高和 `thickness` 控制三轴直径。PixiJS 使用原生 Material3D，返回 `shading: pbr`。

```yaml
materials:
  brass:
    fill: "#FFB344"
    pbr: {metallic: 0.92, roughness: 0.18, clearcoat: 0.25}
lighting:
  environment: studio
  environment_strength: 0.68
  tone_mapping: aces
  exposure: 1
  lights:
    - {kind: directional, position: [-350, -820, 540], target: [440, 360, 0], intensity: 2.5, shadows: true}
```

- 灯光固定在世界坐标中，可用平行光、点光和聚光灯，平行光和聚光灯支持投影。用材质的 `cast_shadow` 和 `receive_shadow` 控制物体投影和接收。跨物体投影需要同一个 `depth_range`。环境可选内置摄影棚、`none` 或项目中 2:1 的 Radiance RGBE 全景 `assets/*.hdr`，上限 4096×2048。
- 基础色乘 `base_color_map`。金属度和粗糙度乘 `metallic_roughness_map` 的 B 和 G，遮蔽使用 `occlusion_map` 的 R。法线使用绿色向上的 `normal_map`。支持自发光颜色和贴图、镜面反射强度、折射率、清漆、透射与厚度、绒面、虹彩及各向异性。实际可见效果依赖灯光、视角和物体背后的场景。
- 贴图使用项目 `assets/` 下已批准的 PNG、JPEG 或 WebP 静帧，每张最多 4096×4096。单场贴图及 HDR 合计不超过 48 MiB、33,554,432 像素。文件绑定到项目指纹，替换后需要重新编译和审看。均使用本地资源。


### 自动与手工调度

- 将导演和布局的 `camera` 设为 `auto`，省略 `layout.shots` 即可自动调度。调度器读取事件阶段、`intent`、动作的接触关系和悬挂时刻。分离时保护两个主体，转向时优先展示空间偏差，捕获前切近景，接触后再交代缓冲。会合并连续的同类取景并过滤太短的镜头。平面中景的自动近景会按动作路径、接触双方和切镜时仍在画面里的上一动作来确定取景范围。自动模式会把接触后的 0.45 秒留给反应。
- 可在 `events.steps[]` 写 `emphasis` 指定观众要看的内容，可选 `establish`、`approach`、`align`、`contact`、`absorb`、`settle`、`detail` 和 `follow`。将 `contact` 放在首次接触前的接近阶段。
- 手工镜头继续使用从零开始的节拍索引。正 `pitch` 从上向下看，负值从下向上看。`distance` 是视点到瞄准点的距离，默认 1600 世界像素。`angle` 只控制画面滚转。`end_zoom` 在当前镜头内平滑推拉。`blend` 跨镜头插值，零表示直接切换。
- 对同一焦点的平面中景硬切，默认 `match_cut: true`。横跳达到画宽 10% 或纵跳达到画高 10% 时，在主体和动作标记的可见范围内调整整镜偏移。接触后 0.45 秒内也会对齐小位移。同轴连续推拉会衔接倍率。刻意跳切时在入镜一侧写 `match_cut: false`。俯仰、滚转、震动、混合及 `keep` 镜头保留各自的调度约束。自动跟拍的镜心移动在两个轴上均不超过对应画幅 5% 时，普通跟拍会改用固定镜头展示小幅余动。
- 普通 `contact` 和悬挂捕获前后 0.25 秒内禁止硬切。接触双方的图层与深度必须一致。通过 `choreography.<事件>.relation.after` 明确后续动作。碰撞后弹开用 `release`，主体随目标运动用 `attach_subject`，目标随主体运动用 `attach_target`。持续连接时两个锚点在接触时的世界坐标误差须在 0.1 像素以内，后续保持重合至本场结束。跟随方应为没有冲突约束的运动节点。需要柔性形变的钢索用 `cable`。旧版可省略 `after`，审看时检查 `post_contact_gap_px`，它是接触后首秒内采样到的最大锚点间距。
- 纯二维插画保留平面镜头。自动调度不会从一张正面插画猜出背面。为主体、平台、支架等需要展现不同表面的节点填写 `depth`，0 为瞄准面，正向朝观众。空间节点使用 `rect` 长方体或 `cylinder` 圆柱，`thickness` 给出纵深，`offset_z` 是部件相对纵深，`taper` 为顶端相对底端的宽度比例。镜头采用透视投影，节点间遮挡仍由图层和 z 顺序控制。平面天空、云层、文字可与立体节点共存。几何体越过近裁剪面时调大距离。视角切换时核对遮挡和标记点。
- 单个场景达到 10 秒时会检查是否始终使用同一个取景。纯标签驱动或只平移缩放独立图层的动作序列会被拦截。捕获前后 0.25 秒禁止切镜。短镜头仍可保持固定机位。若跨场景连续 10 秒的俯仰角相差不足 5°，会在 `boards.<场景>.inspect` 提醒复核。切镜本身不能充当动作证据。
- `sway` 以秒为周期，`rise`、`drift` 为像素振幅，`roll` 为角度振幅，`phase` 为弧度。支架跟随父节点。载荷的 `suspension` 在 `contact` 节拍接管位移，以 `support` 为参照，继承接触时相对速度。`drop` 是静止下沉量，`frequency` 是阻尼振动频率（Hz），`damping` 是指数衰减率。钢索节点的 `cable` 关联左右支点和载荷，指定自然下垂量 `sag`、线宽 `width`、夹持半宽 `grip` 和纵向偏移 `offset_z`。接触前计算箭体和钢索的间隙，接触后按载荷相对支点的位置重绘曲线。

### 事件和动作设计

先说明观众应该从画面推断出的因果关系。每个事件包含 initial、trigger、result、invariants 和有顺序的 steps。过程和反应必须可见。保留静止和停顿作为铺垫或结果。全静态章节可使用原有路径。这里的步骤索引指向 staging 中从零开始的节拍。

```yaml
apple:
  initial: 苹果挂在树枝上，读者低头看书
  trigger: 树枝弯曲，果梗脱离
  result: 苹果撞到发顶后弹开，读者抬头
  invariants: [脱离后树枝回弹不再带动苹果]
  cues: {release: 1.2, contact: 2.2}
  steps:
    - {id: drop, subject: apple, phase: process, start: 1, end: 2, action: 苹果加速落到发顶}
    - {id: recoil, subject: head, phase: reaction, start: 2, end: 3, after: [drop], action: 头部受力下沉}
```

- 每个 step 在 choreography 的场景下有同名条目。after 引用的步骤必须在前面声明且先结束。可同时编排 anticipation、secondary 和 settle。每个 reaction 必须能追溯到 process。
- 自动验证动作采样与解码后的画面。跟拍和小幅转动可触发提示，审看时确认运动是否可读。
- staging 的 at 可使用场内秒数或命名 cue。要跟随批准的脚本，使用 `narration: {release: {section: line_03, edge: end, offset: -0.15}}`，从 cues 移除同名项。项目会在上游 script 或 narration_script 的 sections 中查找唯一的 id 和 start_seconds/end_seconds。允许把词级实测时间直接写入 cues。系统不会从音频自动识别词义。
- invariants 是导演审查说明。需强制执行的部分要编为父子关系、锚点、运动约束或检查点。系统不解释任意自然语言物理定律。

### 用事件规划运动

先写 `events.steps`，再用 `choreography.<事件>.move` 给同名步骤提供运动参数。以[回收舱](../examples/pixijs/studies.py)为例，0.8 秒解除连接，1.8 秒开始侧向修正，3.3 秒制动并展开支腿，4.05 秒锁定支腿，4.8 秒接地。最后一段保留扬尘消散的时间。可以运行 `python -m examples.pixijs.prepare descent valley` 查看实际关键帧和运动报告。

下列片段展示同一组节拍如何连接过程和反应。完整的单场设计可用 `python -m examples.pixijs.studies descent /tmp/descent` 生成。

```yaml
# events.descent.steps 中的两步
- {id: slow, subject: pod, phase: process, intent: brake, start: 3, end: 4, action: 制动时继续下降}
- {id: land, subject: pod, phase: reaction, intent: touchdown, start: 4, end: 5, after: [slow], action: 双脚停在平台}
```

```yaml
# 两个步骤的 move 字段，另需填写参照物、可见结果以及接触锚点
slow: {move: {end_velocity: [10, 50]}}
land: {move: {end_velocity: [0, 0]}}
```

| 声明 | 执行和检查 |
| --- | --- |
| `after: [id]`、`during: id` | 依赖前面已声明的步骤。前者要求驱动步骤已经结束，后者要求动作完整发生在驱动期间。例如两条支腿都在制动期间展开 |
| `intent: coast`、`accelerate`、`brake`、`steer` | 分别要求无外加驱动、持续增速、持续减速且不反向、改变航向。每个动态主体同时只接受一个平移指令 |
| `intent: separate` | 子节点在 `release` 节拍脱离父节点。根据脱离前连接点的轨迹继承世界速度，包括父节点转动带来的速度。提供指向父节点的 `separate` 锚点证明，间距要从重合开始增大 |
| `intent: touchdown` | 用支撑点作为 `pivot`，提供 `ground` 的世界 Y 值和指向静止支撑面的 `contact` 证明。轴心从上方下降到接触面并停住。可在主体的 `supports` 中声明直属支腿的局部归一化脚垫坐标。系统检查左右顺序、穿地、触地后悬空和滑移 |
| `response` | 给次级节点指定 `source` 和 `signal`。用 `full` 指定满响应的驱动加速度、速度或距地阈值。`speed` 随速度缩放，`proximity` 靠近地面时增强。可用 `flutter` 调制尺寸，用 `decay` 指定触地后指数衰减的时间常数 |
| `signal: exhaust` | 用驱动源的固定子节点绘制喷流，轴心设为 `[0.5, 0]` 并定位到喷口，图形沿局部正 Y 延伸。引擎自动朝外加驱动的反方向旋转并调节长度。自由落体和触地后熄灭 |
| `shots[].keep`、`art.cover` | 指定同时保留在安全区的中景节点。固定机位预先按整段轨迹取景，空间物体按投影轮廓复核。跟踪、旋转和混合后仍逐帧校正。用 `cover` 指定铺满背景的矩形节点，每帧检查画幅四角是否在其投影内。透明孔洞和实际遮挡仍需查看画面 |

使用 `velocity`（像素/秒）、`gravity`（正向下，像素/秒²）或步骤的 `intent` 可启用动力学。初速度默认零，脱离和 `match_world` 续接时从上游继承。用 `acceleration` 指定重力以外的世界加速度，或给出 `end_velocity` 由引擎反求恒定驱动。空档沿当前速度继续运动并受重力影响。调整节拍后请重新检查落点。动态主体可旋转，但不要同时写 `delta`、`via`、跳跃、缩放和挤压。普通图形仍可使用原有缓动和位移。

提交 blocking 后查看 `boards.<场景>.motion_review`。每个动作列出世界路程、动态步骤起止速度和需要复核的提示。运动规划检查区间极值，绘制时检查支撑点和背景，预览与交付验证还会抽查动态主体在拍间 25%、50%、75% 处的合成画面和对应解码帧。拍间不足四个帧间隔时需调整帧率或节拍。关闭文字和旁白复核动作原因、转折、接触与余波。程序只检查声明的约束，无法根据画面自动推断物理意图。

### 场景、运动、摄影机和风格

| 数据 | 作用 |
| --- | --- |
| layout.placements | 世界坐标下未旋转的初始矩形，左上为原点，向右和向下为正，单位为像素 |
| art.world、nodes | 世界尺寸与对象表。远、中、近使用 far、middle、near，平面模式下层内按 z 和对象 ID 排序。跨镜头使用同一对象 |
| parent、pivot、release | 归一化轴心。子位移按父对象局部轴计算。release 指定脱离节拍，保留脱离瞬间的变换，随后沿世界轴移动 |
| pin、ground、limits、look_at | 移动锚点、固定半径、轴心地面下限、角度范围与朝向。arm 支持两段 IK，局部正 X 为骨段方向，超出可达范围时伸向目标 |
| move | 位移 delta、相对控制点 via、旋转 turn、比例 scale、透明度增量 fade。并行动作叠加，缩放相乘 |
| behavior | move、walk、run、jump、fall、bounce、roll、land、recoil、settle、reveal。步态用 foot 与 stride 控制支撑期。fall 使用指定距离和时间的二次曲线 |
| layout.shots | 省略时自动选镜。手写时从第零拍开始。center 或 target 二选一，支持 offset、zoom、end_zoom、pitch、yaw、aim_depth、distance、angle、blend、lag、look_ahead 和衰减 shake。blend 为零时切镜，正值为过渡秒数 |
| 连续动作 | 通过单场的多个镜头共享世界坐标、相机约束和刚体状态 |
| style | 背景、命名材质、描边、渐变、光照向量、阴影、圆角、固定种子的纸纹，以及默认缓动、回弹和阻尼 |
| nodes.*.parts | 椭圆、圆角矩形、SVG 路径和文本。部件坐标相对未旋转对象左上角，椭圆、文字与矩形用自身中心定位，路径使用原生路径坐标 |

单场渲染在 `render.json` 中保存 `motion`。程序核对帧时间、合成前后对照得到的主体可见性、编码前的画面和实际解码结果。每场至少一镜要有中间画面。若整场只有静态切图、动作采样全冻结或动作主体在全部采样时刻不可见，验收会失败。查看 `actions[].weakest_at` 定位可辨比例最低的时刻。重心位移小、局部遮挡等写入 `notes`，逐条检查跟拍是否合理、接触点能否看清。


### 分层滤镜与镜头移焦

可在 `treatments.<场景>.style.effects` 中分别指定 `far`、`middle`、`near`。例如给海上捕获场景的远景加轻微虚化与日光辉光，保留中景钢索和挂钩的清晰度。以下为已提交 direction 的局部修改示例，请替换项目与场景 ID。

```yaml
treatments:
  capture:
    style:
      effects:
        far: {blur: 2.5, bloom: 0.72, radius: 26, threshold: 0.84, saturate: 1.12}
        middle: {contrast: 1.08, brightness: 1.04}
```

| 参数 | 单位和范围 | 默认值 |
| --- | --- | --- |
| `blur` | 模糊半径，0 到 64 像素 | 0 |
| `brightness`、`contrast`、`saturate` | 亮度、对比度、饱和度倍数，0 到 4 | 1 |
| `bloom` | 高光辉光强度，0 到 3 | 0，关闭 |
| `threshold` | 提取高光的亮度阈值，0 到 1 | 0.7 |
| `radius` | 辉光采样半径，大于 0 且不超过 64 像素 | 12 |

手动镜头可设置 `shots[].focus_blur`。例如 `focus_blur: {far: [0, 4], middle: [3, 0]}` 会让远景逐渐虚化、中景逐渐清晰。数值是镜头起止的模糊半径，沿镜头进度覆盖该层的 `blur`。有 `blend` 时从上一镜的结束值过渡。未指定的层使用风格值。参见回收舱样例的第二镜。

### 让切点与动作共用时间

以下片段分别合并到对应的设计字段。先给动作分配节拍，再定节拍中的起动、加速和停顿。例中 1 秒长的动作先停 0.1 秒，运动 0.7 秒，最后留 0.2 秒读结果。

```yaml
# choreography.bend.move
turn: 3
window: [0.10, 0.80]
bezier: [0.35, 0.0, 0.25, 1.0]
```

- `window` 使用事件时长的比例。带物理 `intent` 的运动直接改事件起止节拍，保持求解边界一致。自定义曲线的两个 X 控制点须在 0 到 1 之间。也可选 `expo_in`、`quint_out`、`circ_in_out` 等三类曲线各自的 in、out、in_out。单动作的 `damping` 调节 spring，`overshoot` 调节 back。
- 手动机位仍按 `start` 节拍排序。第二镜起可在 `layout.<场景>.shots[]` 加 `cut_on: {event: bend, edge: end, offset: 0.08}`，把实际切点放在运动窗口结束后 80 毫秒。切镜与音效可共用 start、end、peak_speed、release、contact、peak、settle，必须有相应的事件标记。切点乱序、挤压转场时长或违反接触保护会被拒绝。
- 自动机位会保护接触前后的画面。遇到悬挂物受力，若接触特写之后有合适的中景，会按下沉峰值调整切点，让观众同时看到支点与载荷。`timing.cuts` 记录原切点和调整结果。

### 图形与合成

| 字段位置 | 用法与范围 |
| --- | --- |
| `art.nodes.<对象>` | `clip` 是以局部轴心为原点的 SVG 路径。`matte` 引用本场独立二维物件的 alpha，可加 `invert_matte: true`。遮罩源不单独显示，不能嵌套或用作视觉焦点。 |
| `choreography.<事件>.move` | `reveal: true` 可揭示路径、矩形、椭圆与文字。`drawing` 为数组，按从 0 开始的 `part` 索引绑定部件。路径支持 `trim_start: [0, 0.2]`、`trim_end: [0.3, 1]` 和 `morph`。目标路径需要与原路径的命令及坐标数量逐段一致，圆弧先转三次曲线。`stroke_width: [2, 6]` 调描边宽度，`dash_offset: [0, 24]` 配合材质的 `dash: [8, 4]`。 |
| `move.emitter` | 如 `{seed: 7, count: 24, lifetime: 0.45, duration: 0.1, anchor: [0.5, 0], speed: [90, 180], spread: 120, gravity: 450, turbulence: 8, colors: ["#FDBC47"], shape: spark}`。从运动窗口开始发射，可用秒数 `offset` 微调。支持 disc、spark、trail、confetti。每粒保留发射时的世界位置，按图层绘制。 |
| `direction.treatments.<场景>.style` | `shutter: {angle: 180, samples: 5}` 在快门时间内多次求解相机和主体并合成，限制在当前镜头内。每镜可覆盖，支持 2 至 16 个样本。成本随样本数增加，默认关闭。 |
| `shots[].transition` | 用于同一场景内的镜头切换。例如 `{kind: wipe, direction: left, duration: 0.32}`。iris 可指定归一化中心，mask 需要围绕原点、展开后能覆盖画幅的闭合 `path`。shape_match 用 `source` 与 `target` 两物体的投影框对位并开圆形遮罩。转场保持上一镜末态，下一镜继续运动，需要前一镜且不能同时使用相机 blend。 |
| `style.materials.<材质>` | 阴影可指定 `shadow_color`。二维渐变可用 `gradient: {kind: radial, radius: 76, stops: [{offset: 0, color: "#FFFCE0"}, {offset: 0.6, color: "#FFDD75"}, {offset: 1, color: "#F79843"}]}`。linear 要提供不同的局部坐标 `start` 和 `end`。 |
| `style.vignette`、`style.lut` | 暗角强度 0 至 1。调色使用项目内的标准化 3D `.cube` 文件，每轴 2 至 64 点。 |

### 事件音效、节拍与母版

```yaml
# events
grid: {bpm: 100, origin: 0, beats: {cue1: 2, accent: 3.5}}
sounds:
  - {event: drop, edge: contact, asset: assets/hit.wav, gain: 0.8}
```
