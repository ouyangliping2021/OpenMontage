# 用 Revideo 或 PixiJS 制作事件驱动的动画

这是 OpenMontage Auto 1.7 的本地制作路径。Python 编译事件、动作和场景数据，两个后端共用时间轴、物体约束和相机取景，分别合成画面，FFmpeg 可导出 H.264 MP4 和 ProRes MOV。安装后渲染不需要外网或 API 密钥。PixiJS 后端和 Revideo 的辉光效果需要 Chromium 支持 WebGL2。创作者或宿主 Agent 负责把叙事意图转成事件、设计造型并检查成片。命令行不会自动调用模型，也不会替作者签署美术意见。

| 静音样片 | 观察重点 |
| --- | --- |
| [分拣站](../examples/revideo/transfer.mp4) | 6 秒，货箱沿纵深穿过门架，转向压下开关，顶起信号旗。俯视交代路径，平视确认接触，仰视展示结果 |
| [海上捕获](../examples/revideo/capture.mp4) | 16 秒，自动机位、仰视、俯视、挂钩接触和钢索缓冲 |
| [回收舱](../examples/revideo/descent.mp4) | 连接点速度继承、侧向修正、制动、支腿锁定和落地扬尘 |
| [杠杆](../examples/revideo/lever.mp4) | 两脚交替落地，小鸟走远后横梁才转动，梨随横梁升起 |
| [落果](../examples/revideo/apple.mp4) | 树枝弯曲、果实脱离、撞到发顶、头部下沉和果实弹开 |
| [水循环](../examples/revideo/water.mp4) | 水汽上升、云团移动、凝结、降雨和涟漪扩散 |

## 安装与验证

在仓库根目录使用 Bash。已验证的系统是 Linux，Python 3.11、Node 24、Chromium、FFmpeg 和 ffprobe。使用仓库的 Node 版本文件或受支持的较新 LTS。需要 FFmpeg 支持 libx264。可用 `export CHROMIUM=/path/to/chrome` 指定本地浏览器。如果主目录只读，给 npm 和 Python 缓存指定可写目录。

```bash
test -x .venv/bin/python || python3.11 -m venv .venv
source .venv/bin/activate
make install-dev install-animation
make test-animation
```

`make install-animation` 用锁文件安装两个后端。`make install-revideo` 和 `make test-revideo` 仍可用。测试包括 TypeScript 检查、真实浏览器渲染、遮挡、重复采样一致性、四组自动取景预览、两个后端各八组样片导出和交付，以及带音效的透明母版。部署时保留 `revideo-composer/src`、`render.mjs`、`physics.mjs`、锁文件与安装的依赖，使用相同的字体、浏览器与 FFmpeg 版本。在隔离的非特权环境中运行。计划文件只向浏览器传入数据，浏览器会拒绝网络请求。不要把本地 CLI 直接暴露为公共网络服务。

## 选择后端

| 计划中的 runtime | 视觉制作和 compose 步骤的工具 | 成像方式 |
| --- | --- | --- |
| `revideo` | `revideo_compose` | Revideo 场景、信号、矢量路径与投影面片 |
| `pixijs` | `pixijs_compose` | PixiJS 8.24.0 精灵、滤镜和遮罩，官方 `@pixi/3d` 0.2.1 网格、透视相机和深度缓冲 |

用不同项目名比较同一份创作输入。首条命令停在导演审看，按 `status` 的指引审看后再用原项目名加 `--resume` 继续。省略 `--runtime` 新建示例时默认使用 Revideo，恢复时读取已有计划。

```bash
python -m examples.revideo.prepare transfer line-r --runtime revideo
python -m examples.revideo.prepare transfer line-p --runtime pixijs
python -m lib.production status line-p --brief
python -m examples.revideo.prepare lever grove --runtime pixijs --reference examples/revideo/water.mp4
```

后文中的 `animation` 和 `animation-schema` 命令对两者通用。显式命令 `revideo` 和 `pixijs` 会检查项目后端。不要在已审看的项目里手改后端。两边共用 `artifacts/visual/timeline.json` 的格式，保留历史字段名 `revideo`。切换后端需要独立的渲染、签收与验收记录。

在 PixiJS 中，省略物件的 `depth` 会使用二维图层。设置 `depth` 后，长方体、球体、柱体和缆索使用原生三维网格。需要多个物件穿插或纵深运动时，给场景声明 `depth_range`，所有中景实体共用深度缓冲。未声明时，独立空间物件仍按设计的图层顺序合成。在 PixiJS 中可以[导入 glTF、驱动骨骼与形变、设计跟焦和 GPU 粒子](pixi3d.md)。使用代理几何体先规划取景，再用实际网格检查关键帧。路径和文字先绘制到局部纹理，放大镜头请审看边缘或使用超采样。两个后端的抗锯齿、阴影和滤镜会有像素差异。

`stills` 返回的 `state` 指向 `artifacts/<runtime>/<批次>/state.json`。逐拍检查 `at`、`focus`、世界姿态 `world`、相机 `camera`、投影框 `subject` 和实际像素可见率 `fraction`。相机数组依次为中心 X、中心 Y、缩放、滚转、俯仰、距离、偏航、目标深度。用 `image` 和 `mask` 复核焦点遮挡，运动流畅度要看导出的连续画面。

## 前期设计与审看

新建 Revideo 或 PixiJS 项目时省略版本即可选择 Auto 1.7。冻结的 1.6 项目沿用原有流程，按 `revideo-schema legacy-blocking` 提交动作。冻结的 1.5 项目保留原阶段顺序，原版的 motion 输入结构可用 `revideo-schema legacy-motion` 查询。引擎文件变动后，旧的渲染凭据可能失效，需要重新渲染。

生产时每次只编写当前阶段的输入。用 `python -m lib.production status ID --brief` 读取 `visual.next`、提交命令、输入结构和审看清单。先看上一步输出，发现问题就从最早受影响的阶段返工。Agent 在本地完成审看，原计划要求的人工确认或独立评审仍然保留。

| 阶段 | 作者决定 | 在项目的 artifacts 目录中检查 |
| --- | --- | --- |
| 03 导演 | 每场的观众判断、造型语言、材质参数、镜头策略、事件触发和反应 | `scene_plan.json`、`art_direction.json`、`visual/events.json`、`03_direction/brief.json` |
| 04 场景与原画 | 环境和主体的关系、物件、局部尺寸、造型、支撑、深度、材料 ID | `visual/sets.json`、`04_art_design/design.json`、每场一张对象原画 SVG |
| 05 布局与调度 | 物件摆放、留白、视线、动作轨迹、镜头时序、遮挡 | `visual/layout.json`、`visual/staging.json`、`05_layout_staging/blocking.json`、`notes.json` 及每场的 `shots.json`、`storyboard.svg` 和预演数据 `scene.json` |

[对象原画](revideo-preproduction/art.svg) · [逐拍分镜](revideo-preproduction/storyboard.svg) · [机位与视线交接](revideo-preproduction/shots.json) · [这版分镜的审看记录](revideo-preproduction/storyboard-review.json)

03 的 `treatments.<场景>.style` 直接决定背景、材质和光照参数，颜色必须在全片调色板中。每场的 `camera` 可选 `auto`、`level`（全程平视）或 `manual`。文字阐述由作者审看，程序不从自由文本推断造型或机位。04 的 `sizes` 按对象给出局部宽高。05 的 `placements` 必须使用已审尺寸，`layout.camera` 必须与 03 一致，手动机位在 `layout.shots` 中提交。自动机位在分镜审看前求解并锁定。SVG 展示造型、构图与动作位置，渐变、光照、遮挡和实际像素还要看 Revideo 关键帧。

确实需要展示不同视角时，在 03 的 `treatments.<场景>.required_angles` 中填写所需角度，例如 `[low, high, level]`。仰视和俯视需要在 04 设计带纵深的主体。05 取镜头中点的实际俯仰角验收，仰视须 ≤ −5°，俯视须 ≥ 5°，其余为平视。只有焦点具有空间几何时才计入仰视和俯视。平面示意图可以用 `level`。省略此字段时由作者判断该场需要哪些视角。

每次到达 `direction_review`、`art_review`、`choreography_review` 或 `storyboard_review` 时，打开 `visual.review.files`。逐场填写一份 JSON 或 YAML，对照 `visual.review.scenes` 中的键逐项写观察。导演阶段需要 narrative、art、camera、cause，原画阶段按对象 ID，联合设计按事件 ID，分镜阶段按镜头起始秒数字符串及返回的检查项。下面是结构示意，按当前返回值填写所有键。

```yaml
revision: "<本次 visual.review.revision>"
scenes:
  lever:
    accepted: true
    evidence:
      "0": "<这一镜的动作、构图与焦点变化>"
    decision: "<保留这版的具体依据>"
```

分镜按 `storyboard.svg` 中的 in、mid、out 检查入镜、镜中和出镜。相邻 out / in 可以直接对照切点两侧的画面。`shots.json` 的 `views` 记录实际镜心、倍率、滚转、俯仰、水平转角和瞄准深度，包含跟踪、混合及安全区校正。`cut_delta_px` 记录同一焦点在硬切前后的屏幕位移，横向向右、纵向向下为正。若审看清单含 `inspection_notes`，请对照 `notes.json` 说明构图和运镜判断。若含 `contact:<动作 ID>`，请结合 `scene.json` 中的 `motion_review` 检查接触后的分离或连接。

只有符合创作目标时才提交通过。返工后要重新审看。四次审看记录 保存在对应的编号目录下。工作流会核对当前阶段凭据、文件与 `workflow.json`。重提阶段时，手动改过的下游生成文件会保存在 `history/<旧版本>/modified/`。系统可以检查版本、证据覆盖和结构化约束，判断审美、理解叙事仍是作者的责任。

### 先联合设计，再求解

在 `staging` 之后逐事件提交 `choreography`。用 `python -m examples.revideo.studies transfer /tmp/transfer` 导出可编辑草稿。按下文的 `myfilm` 流程逐步提交，也可用 `python -m examples.revideo.prepare transfer sorting` 开始，在每次审看后加 `--resume` 继续。首次求解前检查 `artifacts/05_layout_staging/<场景>/plan.json`。其中每条事件都关联因果、节拍、主体、参照物、位移及适用机位。

```yaml
# choreography.yaml 的一个事件片段，手动机位来自 layout.shots
transfer:
  feed:
    reference: scanner
    read: 货箱从门架后方穿过，停在横向传送带上
    move: {depth_delta: 525}
    expect: forward
```

- 在 `art` 为需要纵深或动态遮挡的场景设置 `depth_range: [-550, 550]`。它限制轴心深度。Z 正向指向初始观察者。实体用 `middle` 层，指定初始世界 `depth`，用带厚度的矩形或圆柱构建。平面背景和前景放在 `far` 与 `near`。镜头移动或物体交错时，实体按透视投影的面片深度遮挡。保留原平面分层的场景可省略范围。
- `reference` 指向另一个已设计对象。发生接触时与 `relation.target` 一致。空间场景的过程与反应都要指定 `expect`。左右、上下、前后分别用 left/right、up/down、forward/back 表示相对参照物的世界轴位移。closer/farther 检查两轴心间的距离变化。turn/resize 检查主体自身的角度或尺寸变化。检查比较首尾，轨迹中间的碰撞仍需审看。
- `depth_delta` 按动作缓动曲线改变深度。子物体继承父物体的纵深位移，脱离后保留脱离时的深度。接触检查使用两侧锚点的 XYZ，锚点在各自轴心的深度平面上。需由碰撞决定运动时，使用下方的刚体设置。
- 空间场景的自动机位对过程和反应要求 `view` 或事件已有的 `emphasis`，例如 align、contact、detail。自动调度会合并过短镜头并保护接触时刻。手动机位可用 `yaw` 水平绕拍、`pitch` 俯仰，单位为度。固定镜头用 `aim_depth` 指定瞄准深度，跟拍从目标取得深度。
- 审看 `plan.json` 和初始正视、俯视图 `space.svg`，按事件 ID 提交 `choreography_review`。此时没有编译场景。之后在 `blocking` 为每场提交空对象，例如 `apple: {}`。也可保留可选的 `marks`，不能在这里重写运动。程序对每个事件采样 17 次，将求解的世界位置、镜头与实际覆盖区间写入 `coverage.json`。用 `routes.svg` 对照轴心轨迹，用分镜与实拍渲染检查遮挡。两张空间图仅在设置了 `depth_range` 时生成。
- 如需修改动作，重新提交对应的设计阶段。审看、分镜、运动及后续凭据会随之失效。

### 刚体碰撞与 PBR

用 `python -m examples.revideo.prepare impact studio --runtime pixijs` 建立四秒的骨牌样片项目。对照版可用 `python -m examples.revideo.prepare impact studio-r --runtime revideo`。两版都只给黄铜球一次冲量，五块骨牌的翻倒时间、反弹和最终姿态来自碰撞。用 `python -m pytest tests/lib/test_revideo.py -k 'impact or rigid or pixijs_pbr'` 运行包含真实导出的测试。测试使用固定审看数据，创作项目照常审看。

#### 让碰撞决定动作

1. 在 `art.<场景>.physics` 声明重力。每个场景只有一个物理世界。二维使用 `gravity: [0, 981]`，三维使用 `gravity: [0, 981, 0]` 并设置 `depth_range`。坐标沿用画布像素，Y 向下、Z 朝观众。默认 `pixels_per_meter: 100` 用于求解容差，速度和重力仍以像素和秒为单位。默认每秒 120 步，允许 30–480 步，默认每步 8 次求解迭代。每场最多 50 万个物件步。
2. 给中景中的碰撞物件设置 `nodes.<物件>.body`。固定地面用 `mode: fixed`，按已有动作轨道推动其他物件的推杆用 `mode: kinematic`，受力物件用 `mode: dynamic`。动态体可设置质量、摩擦、恢复系数、初速度、角速度、重力倍率、线性与角阻尼、连续碰撞检测和旋转锁。二维 `spin` 用度/秒，三维用 XYZ 三分量。三维 `planar: true` 只允许 XY 平移与绕 Z 转动。
3. 碰撞体默认是包围盒。可选 `shape: ball`、`capsule` 或三维 `cylinder`。复杂外形用 `colliders` 列出多个局部形状，也可用 `shape: hull` 加凸包顶点 `points`。尺寸是全长，球各轴等长，胶囊和柱体沿 Y 轴，`offset` 相对轴心，`angle` 绕 Z 轴，`weight` 用于分配质量。凹物体应拆成多个凸碰撞体。三维动态体的附属造型请放在同一节点的 `parts` 内。
4. 在 `choreography.<场景>.<事件>.move` 给动态体设置瞬时冲量。冲量按质量乘像素/秒计，施力点偏移以世界轴相对物体轴心表示，在动作窗口开始后首个求解步施加。不要再给动态体手写位移、缩放、旋转或解析运动指令。通过 `impact_with` 将指定对象间在窗口内首次开始接触的时间绑定到事件的 `contact`，接触缺失时停止编译。可用该标记安排剪辑和已有音效。
5. 在 `blocking` 阶段先运行锁定版本的 Rapier 2D 或 3D，再生成动态分镜。检查 `artifacts/05_layout_staging/<场景>/timing.json` 中的 `simulation.contacts`，包括初始支撑接触，和各事件的 `marks`。检查接触前后是否看得见原因和反应。两个后端在固定步之间插值，同一时间跳转、快门子帧与导出使用同一份轨道。切镜不会重置模拟。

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

在 `direction.treatments.<场景>.style` 声明材质和灯光。导入的 glTF 网格保留原材质。内建空间实体通过 `pbr` 启用物理着色。球体用 `kind: sphere`，以宽、高和 `thickness` 控制三轴直径。PixiJS 使用原生 Material3D，返回 `shading: pbr`。Revideo 保留几何、运动和色板，按面明暗绘制，返回 `shading: vector_fallback`。应在 PixiJS 的实际关键帧和连续片段中检查反射、亮部与阴影。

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


### 核对版本

`artifacts/workflow.json` 列出当前有效阶段的 UTC 提交时间、版本、父记录摘要和文件指纹。原始提交记录位于 `artifacts/history/<版本>/receipt.json`。返工时旧的流程生成文件移到对应历史目录，外部素材、渲染文件保留。用以下命令只读检查目录或直接检查压缩包。

```bash
python -m lib.artifact_audit /path/to/artifacts
python -m lib.artifact_audit /path/to/artifacts.zip
```

返回码 0 表示所查文件一致，1 表示发现冲突，2 表示缺少证据或读取失败。可以省略大型关键帧目录，仍可核对时间轴与场景差异。旧包若缺少流程记录，无法从修改时间还原首次创作时间。离线一致性检查不证明审看行为，也不验证包外视频。

## 局部返工

这两种后端的 Auto 1.7 工程可在当前视觉制作阶段用 `--patch` 修改已提交的 direction、sets、art、layout、staging、choreography、blocking。普通提交保留原有整阶段替换行为。先检查 `status` 和现有设计，选择最早受影响的阶段。下例把 apple 场景第三个手动机位的中心改到画布上的指定位置。

```bash
python -m lib.production visual orchard layout - --patch <<'YAML'
apple:
  shots:
    2:
      center: [492, 268]
YAML
python -m lib.production status orchard --brief
```

字典逐项合并，列表可按从零开始的下标修改，直接传入列表则整体替换。系统从历史凭据校验原稿，按依赖顺序重新检查后续输入。每一步独立保存，遇到不相容的旧输入会停在该阶段，可在 `status` 中查看下一步。

- 返回的 `review.scenes` 只列本次应审的证据。照常提交当前 revision、逐项观察和决定。系统从历史审看恢复 `review.retained` 里的记录，保留来源版本。已有证据缺失、编译器变更或依赖变化时需要重新审看。修改前的旧项目首次返工可能需要全量审看。
- 修改材质会影响使用该材质的物件。修改摄影机还会影响关联动作与相邻切点。独立且输入一致的场景可复用上次编译。自动恢复最多到 motion，仍需核对实际关键帧、预览和最终输出。
- `cache.shots`、`cache.reused`、`cache.rendered_frames` 分别记录镜头数、复用数、实际绘制帧数。项目下 `.revideo-cache` 保存至多 512 MiB 的无损镜头缓存。相同帧率的预览和成片可以共用原始画面，编码与验收各自执行。更改某镜头的相机还会刷新从它过渡的下一镜。改动场景内的动作或造型会刷新该场景。缓存缺失或校验失败时重新绘制。

## 从一条样片开始

以下命令面向新项目。示例默认 Standard 本地验收，每一步都保留实际的静帧和动态自查。使用 `apple` 或 `water` 替换 `lever` 时，为项目选择新的 ID，检查记录也使用对应场景名。

```bash
python -m examples.revideo.prepare lever orchard
python -m lib.production status orchard --brief
```

示例使用预写的设计草稿，停在导演审看。每次按上节审看当前产出，用实际的审看文件继续。示例不会代填审看意见。

```bash
python -m lib.production visual orchard direction_review direction_review.yaml
python -m examples.revideo.prepare lever orchard --resume
# 查看对象原画后
python -m lib.production visual orchard art_review art_review.yaml
python -m examples.revideo.prepare lever orchard --resume
# 核对逐事件的参照物、空间变化和机位后
python -m lib.production visual orchard choreography_review choreography_review.yaml
python -m examples.revideo.prepare lever orchard --resume
# 播放 animatic.mp4，并核对 timing.json、分镜和镜头表后
python -m lib.production visual orchard storyboard_review storyboard_review.yaml
python -m examples.revideo.prepare lever orchard --resume
```

打开返回的关键帧和主体蒙版。审看放大后的轮廓、接触面、遮挡和缩小后的视线交接。下列命令读取你的实际观察。对每个场景提交一条具体判断。

```bash
read -r -p '关键帧中观察到什么？保留还是修改？ ' observation
python -c 'import json,sys;print(json.dumps({"lever":sys.argv[1]}))' "$observation" |
  python -m lib.production visual orchard inspect -
python -m lib.production animation orchard bind
python -m lib.production animation orchard master --fps 30
```

`master` 输出实际全分辨率影片，并验证关键帧和拍间动作。播放返回的 `video`，检查静音下是否先看到原因再看到结果，逐帧检查最难的接触动作。需要返工时从最早受影响的阶段重新提交，所有后续验收自动失效。

```bash
read -r -p '动作先后和接触是否可信？指出观察和决定 ' observation
python -c 'import json,sys;print(json.dumps({"lever":sys.argv[1]}))' "$observation" |
  python -m lib.production visual orchard ready -
P="${OPENMONTAGE_PROJECTS_DIR:-projects}/orchard"
VIDEO=$(python -c 'import json,sys;print(json.load(open(sys.argv[1]))["video"])' "$P/artifacts/visual/preview.json")
python -m lib.production visual orchard proof "$VIDEO"
```

逐张查看 proof 输出中的取帧和拼图。按[本地交付格式](auto-visual-review.zh-CN.md#复现果园示例)填写自己的 `save.yaml`，使用当前样片的真实文件名、分辨率、时长、proof ID 和每拍观察。下面是杠杆样片的结构。尖括号内容均须替换。

```yaml
stage: compose
status: completed
artifacts:
  render_report:
    version: '1.0'
    outputs:
      - {path: 'renders/<实际文件>.mp4', format: mp4, resolution: 960x540, duration_seconds: 6}
    metadata:
      artwork:
        'renders/<实际文件>.mp4':
          lever:
            proof: '<本次 proof 返回的摘要>'
            observations: ['<第 0 拍>', '<第 1 拍>', '<第 2 拍>', '<第 3 拍>', '<第 4 拍>']
            weakest: 3
            decision: '<最弱一拍的观察和处理决定>'
```

```bash
python -m lib.production save orchard save.yaml
python -m lib.production status orchard --brief
```

交付后检查 `finished`、输出文件路径和 SHA-256。Pro、盲审、终审和人工确认仍遵循原项目的[评审协议](visual-workflow.md#render-and-inspect)。使用独立 build 时，在 build 中完成 ready，提交的 composition.entry 使用 bind 返回值，在 compose 中导出或复用已验收母版。

### 草稿与正式导出

- 先看低分辨率样片时用 `revideo ID preview --fps 20` 替换 master。完成 ready 后执行 `python -m lib.production animation ID final --fps 30`，对 final 返回的新路径执行 proof。
- 使用 master 时直接对原文件执行 proof。普通预览改名或用其它文件冒充 Revideo 成片会被拒绝。
- 若有已获授权的最终混音，放入项目的 assets 目录，在 bind 时使用 `--audio assets/audio/mix.wav`。音轨随源码一起绑定，编码时补静音或截至影片时长。不要把未获批准的参考素材用作交付音轨。没有音轨默认静音。
- 可用帧率为 12 至 60 的整数。画布尺寸须为偶数，总像素不超过 3840×2160，单次渲染不超过 216000 帧。实际可制作长度取决于磁盘、内存、对象数量和执行预算。以上是输入上限，并非吞吐量承诺。

## 按动作选机位

[海上捕获样片](../examples/revideo/capture.mp4)为 16 秒无字幕的机构示意。它用一份世界坐标、同一段运动和两股钢索演示镜头变化。几何尺寸、阻尼和动作时间用于讲解，未经航天工程标定。样片采用自动镜头表和[分层滤镜示例](#分层滤镜与镜头移焦)的光效参数，按每秒 24 帧渲染。

```bash
python -m examples.revideo.prepare capture offshore
python -m examples.revideo.studies capture /tmp/offshore-design
```

第一条命令会在导演审看处暂停。按前文继续，在分镜审看时可查看 `boards.capture.shot_list`。第二条命令将可编辑输入写到新目录。复用时选择新的项目名和目录。

| 样片时间 | 机位 | 观众要看清什么 |
| --- | --- | --- |
| 0 至 2.4 秒 | 平视全景 | 塔架、箭体和甲板的尺度关系 |
| 2.4 至 5 秒 | 仰视 34°，跟随推近 | 从下方看见喷口和塔架底面，感受逼近 |
| 5 至 8.5 秒 | 俯视 56° | 用甲板上表面、前后钢索判断横向偏差 |
| 8.5 至约 10.70 秒 | 平视近景 | 留在同一机位观察挂钩接近、扣住和钢索开始变形 |
| 约 10.70 至 13.55 秒 | 低角度中景 | 在约 11.05 秒的下沉峰值前切入，同时看两端支点和载荷 |
| 13.55 至 16 秒 | 回到全景 | 确认箭体稳定悬挂、船体仍在起伏 |

### 自动与手工调度

- 将导演和布局的 `camera` 设为 `auto`，省略 `layout.shots` 即可自动调度。调度器读取事件阶段、`intent`、动作的接触关系和悬挂时刻。分离时保护两个主体，转向时优先展示空间偏差，捕获前切近景，接触后再交代缓冲。会合并连续的同类取景并过滤太短的镜头。平面中景的自动近景会按动作路径、接触双方和切镜时仍在画面里的上一动作来确定取景范围。自动模式会把接触后的 0.45 秒留给反应。
- 可在 `events.steps[]` 写 `emphasis` 指定观众要看的内容，可选 `establish`、`approach`、`align`、`contact`、`absorb`、`settle`、`detail` 和 `follow`。将 `contact` 放在首次接触前的接近阶段。
- 手工镜头继续使用从零开始的节拍索引。正 `pitch` 从上向下看，负值从下向上看。`distance` 是视点到瞄准点的距离，默认 1600 世界像素。`angle` 只控制画面滚转。`end_zoom` 在当前镜头内平滑推拉。`blend` 跨镜头插值，零表示直接切换。
- 对同一焦点的平面中景硬切，默认 `match_cut: true`。横跳达到画宽 10% 或纵跳达到画高 10% 时，在主体和动作标记的可见范围内调整整镜偏移。接触后 0.45 秒内也会对齐小位移。同轴连续推拉会衔接倍率。刻意跳切时在入镜一侧写 `match_cut: false`。俯仰、滚转、震动、混合及 `keep` 镜头保留各自的调度约束。自动跟拍的镜心移动在两个轴上均不超过对应画幅 5% 时，普通跟拍会改用固定镜头展示小幅余动。
- 普通 `contact` 和悬挂捕获前后 0.25 秒内禁止硬切。接触双方的图层与深度必须一致。通过 `choreography.<场景>.<事件>.relation.after` 明确后续动作。碰撞后弹开用 `release`，主体随目标运动用 `attach_subject`，目标随主体运动用 `attach_target`。持续连接时两个锚点在接触时的世界坐标误差须在 0.1 像素以内，后续保持重合至本场结束。跟随方应为没有冲突约束的运动节点。需要柔性形变的钢索用 `cable`。旧版可省略 `after`，审看时检查 `post_contact_gap_px`，它是接触后首秒内采样到的最大锚点间距。
- 纯二维插画保留平面镜头。自动调度不会从一张正面插画猜出背面。为主体、平台、支架等需要展现不同表面的节点填写 `depth`，0 为瞄准面，正向朝观众。空间节点使用 `rect` 长方体或 `cylinder` 圆柱，`thickness` 给出纵深，`offset_z` 是部件相对纵深，`taper` 为顶端相对底端的宽度比例。镜头采用透视投影，节点间遮挡仍由图层和 z 顺序控制。平面天空、云层、文字可与立体节点共存。几何体越过近裁剪面时调大距离。视角切换时核对遮挡和标记点。
- 单个场景达到 10 秒时会检查是否始终使用同一个取景。纯标签驱动或只平移缩放独立图层的动作序列会被拦截。捕获前后 0.25 秒禁止切镜。短镜头仍可保持固定机位。若跨场景连续 10 秒的俯仰角相差不足 5°，会在 `boards.<场景>.inspect` 提醒复核。切镜本身不能充当动作证据。
- `sway` 以秒为周期，`rise`、`drift` 为像素振幅，`roll` 为角度振幅，`phase` 为弧度。支架跟随父节点。载荷的 `suspension` 在 `contact` 节拍接管位移，以 `support` 为参照，继承接触时相对速度。`drop` 是静止下沉量，`frequency` 是阻尼振动频率（Hz），`damping` 是指数衰减率。钢索节点的 `cable` 关联左右支点和载荷，指定自然下垂量 `sag`、线宽 `width`、夹持半宽 `grip` 和纵向偏移 `offset_z`。接触前计算箭体和钢索的间隙，接触后按载荷相对支点的位置重绘曲线。

## 创作自己的世界

从[示例源代码](../examples/revideo/studies.py)生成可编辑的分步输入，或直接编写自己的 YAML。每条影片应独立设计美术、事件和镜头。用下面的命令检查结构。

```bash
python -m examples.revideo.studies apple /tmp/my-design
python -m lib.production animation-schema events
python -m lib.production animation-schema art
python -m lib.production animation-schema choreography
python -m lib.production animation-schema blocking
python -m lib.production check /tmp/my-design/plan.yaml
```

计划需采用 `mode: auto` 和 `method: code_only`、`code_with_assets` 或 `auto`。在视觉制作阶段和 compose 的 tools 中声明所选后端对应的工具，并允许代码动画。新建 compose-only 工程后按以下顺序提交。先完成上游脚本、实测配音和风格确认。不要改动已批准的分镜。

```bash
set -e
D=/tmp/my-design
python -m lib.production init myfilm --plan "$D/plan.yaml"
python -m lib.production start myfilm
python -m lib.production visual myfilm scenes "$D/scenes.yaml"
python -m lib.production visual myfilm direction "$D/direction.yaml"
python -m lib.production visual myfilm events "$D/events.yaml"
# 查看导演材料并编写审看记录
python -m lib.production visual myfilm direction_review "$D/direction_review.yaml"
python -m lib.production visual myfilm sets "$D/sets.yaml"
python -m lib.production visual myfilm art "$D/art.yaml"
# 核对各对象的原画
python -m lib.production visual myfilm art_review "$D/art_review.yaml"
python -m lib.production visual myfilm layout "$D/layout.yaml"
python -m lib.production visual myfilm staging "$D/staging.yaml"
python -m lib.production visual myfilm choreography "$D/choreography.yaml"
# 逐项审看本次联合设计后
python -m lib.production visual myfilm choreography_review "$D/choreography_review.yaml"
python -m lib.production visual myfilm blocking "$D/blocking.yaml"
# 播放 animatic.mp4，并查看 timing.json、分镜、镜头表及遮挡提示
python -m lib.production visual myfilm storyboard_review "$D/storyboard_review.yaml"
python -m lib.production visual myfilm motion
python -m lib.production animation myfilm stills
```

motion 命令不接受第二套造型或动作数据，只发布已审分镜。按上文完成 inspect、bind、preview 或 master、ready、proof 和交付。改动布局、造型或动作后需要重新出图并审看。运行时或锁文件变更后请重新从 blocking 生成，不要复用先前的来源记录。多场景使用全片绝对秒数。时间窗从零连续覆盖影片。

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
- process、reaction 和带 relation 的事件自动生成动作检查。接触和分离检查世界空间里的锚点关系。允许跟拍抵消屏幕位移、小幅转动以及中途运动后回到原位。单靠移动镜头或改变透明度无法通过检查。旧版色块和 target_color 可保留作标注，Revideo 不依赖它们判定动作或取景。
- staging 的 at 可使用绝对秒数或命名 cue。要跟随批准的脚本，使用 `narration: {release: {section: line_03, edge: end, offset: -0.15}}`，从 cues 移除同名项。项目会在上游 script 或 narration_script 的 sections 中查找唯一的 id 和 start_seconds/end_seconds。允许把词级实测时间直接写入 cues。系统不会从音频自动识别词义。
- invariants 是导演审查说明。需强制执行的部分要编为父子关系、锚点、运动约束或检查点。系统不解释任意自然语言物理定律。

### 用事件规划运动

先写 `events.steps`，再用 `choreography.<场景>.<事件>.move` 给同名步骤提供运动参数。以[回收舱](../examples/revideo/studies.py)为例，0.8 秒解除连接，1.8 秒开始侧向修正，3.3 秒制动并展开支腿，4.05 秒锁定支腿，4.8 秒接地。最后一段保留扬尘消散的时间。可以运行 `python -m examples.revideo.prepare descent valley` 查看实际关键帧和运动报告。

下列片段展示同一组节拍如何连接过程和反应。完整的分阶段输入可用 `python -m examples.revideo.studies descent /tmp/descent` 生成。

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
| match_world 与 staging.carry | 前者跨场景校验世界姿态与原画，允许摄影机切换。后者要求前后节拍投影姿态相同 |
| style | 背景、命名材质、描边、渐变、光照向量、阴影、圆角、固定种子的纸纹，以及默认缓动、回弹和阻尼 |
| nodes.*.parts | 椭圆、圆角矩形、SVG 路径和文本。部件坐标相对未旋转对象左上角，椭圆、文字与矩形用自身中心定位，路径使用原生路径坐标 |

预览、母版和最终渲染返回 `motion_check`。程序核对帧时间、合成前后对照得到的主体可见性、编码前的画面和实际解码结果。每场至少一镜要有中间画面。若整场只有静态切图、动作采样全冻结或动作主体在全部采样时刻不可见，验收会失败。查看 `actions[].weakest_at` 定位可辨比例最低的时刻。重心位移小、局部遮挡等写入 `notes`，逐条检查跟拍是否合理、接触点能否看清。

设计阶段返回布局图、越界留白和遮挡提示。stills 还会用完整画面、隐藏主体的画面与主体单层计算可辨像素占比、蒙版和可辨区域重心。该指标同时受对比度和遮挡影响。它不能证明观众看懂因果。需要作者检查完整播放、最弱一拍和最难的接触动作。

### 分层滤镜与镜头移焦

03 可在 `treatments.<场景>.style.effects` 中分别指定 `far`、`middle`、`near`。例如给海上捕获场景的远景加轻微虚化与日光辉光，保留中景钢索和挂钩的清晰度。以下为已提交 direction 的局部修改示例，请替换项目与场景 ID。

```bash
python -m lib.production visual offshore direction - --patch <<'YAML'
treatments:
  capture:
    style:
      effects:
        far: {blur: 2.5, bloom: 0.72, radius: 26, threshold: 0.84, saturate: 1.12}
        middle: {contrast: 1.08, brightness: 1.04}
YAML
```

| 参数 | 单位和范围 | 默认值 |
| --- | --- | --- |
| `blur` | 模糊半径，0 到 64 像素 | 0 |
| `brightness`、`contrast`、`saturate` | 亮度、对比度、饱和度倍数，0 到 4 | 1 |
| `bloom` | 高光辉光强度，0 到 3 | 0，关闭 |
| `threshold` | 提取高光的亮度阈值，0 到 1 | 0.7 |
| `radius` | 辉光采样半径，大于 0 且不超过 64 像素 | 12 |

05 手动镜头可设置 `shots[].focus_blur`。例如 `focus_blur: {far: [0, 4], middle: [3, 0]}` 会让远景逐渐虚化、中景逐渐清晰。数值是镜头起止的模糊半径，沿镜头进度覆盖该层的 `blur`。有 `blend` 时从上一镜的结束值过渡。未指定的层使用风格值。参见回收舱样例的第二镜。

模糊和调色使用 Revideo 原生滤镜。辉光使用 Revideo 的 WebGL2 片元着色器。启用辉光时，缺少 WebGL2 或编译失败会中止渲染并报告原因。可用支持 WebGL2 的软件渲染环境，代价是导出耗时增加。景深效果按图层控制，同一层内的物体共享参数。在 `depth_range` 场景内，立体物件按遮挡关系合成到中景。远近景是平面图层。请检查实际关键帧和解码画面，避免高光或虚化掩盖接触细节。

### 时间轴与渲染校验

Python 在镜头开始前传入动作轨道、约束顺序、边界条件、局部网格和镜头参数。Revideo 的 `tween` 推进绝对时间信号。每个采样时刻依次计算世界姿态与约束链、相机取景、投影和可见面。二维物件使用 Scene2D、Node、Path、Rect、Circle 和 Txt。空间实体使用自定义节点绘制投影面片。静帧跳转和连续播放共用同一套求解逻辑。

Python 在镜头首尾、关键帧和验收采样点提供独立参考值，核对世界姿态、相机参数和屏幕投影。被核对的分量绝对误差达到 `0.0001` 时停止渲染。Revideo 用信号时钟推进，PixiJS 直接按绝对帧时间采样并手动渲染。可见性和编码检查另行比较合成、遮罩与解码画面。刚体模拟与物理着色仍需通过画面审看。PixiJS 支持按三维深度缓冲计算的景深。自动检查覆盖投影和可见性，美术与可读性仍要由审看者判断。

## 先看动作节奏，再做正式渲染

在 Auto 1.7 的 `blocking` 阶段，每场会在 `artifacts/05_layout_staging/<场景>/` 生成两份可回溯的文件，早于 `motion` 和 `stills`。

- 播放 `animatic.mp4`。12 fps 的低分辨率分镜沿用求解后的相机、物体和约束，用来判断预备动作是否太短、受力是否看得见、切镜是否打断因果。字幕显示全片秒数、景别和动作标记。它省略最终材质、合成、音效和部分路径细节。没有 SVG 解码器或场景较长时使用简化轮廓。遮罩、形变、转场和最终质感要看后续渲染。
- 打开 `timing.json`。每个事件的 `holds_seconds` 记录前后预留时长，`spacing_px` 和 `rotation_deg` 记录运动窗口内等时采样的 16 段世界位移与转角。跟拍时即使主体停在屏幕中央，也能检查真实运动。`coverage` 对应实际镜头区间，`inspect` 提示靠近动作标记的切点。`peak_speed` 是最快采样段的中点估算，悬挂系统的 `peak` 按相对支点的位移导数求解，两者含义不同。
- 在 `storyboard_review` 的场景条目中填写 `animatic` 观察，写明最弱时刻、这一帧应读懂的动作、镜头是否交代了原因和后果。需要返工时先改 `choreography` 或 `layout`。重提会更新相关文件和审看范围。

### 让切点与动作共用时间

以下片段分别合并到对应的设计字段。先给动作分配节拍，再定节拍中的起动、加速和停顿。例中 1 秒长的动作先停 0.1 秒，运动 0.7 秒，最后留 0.2 秒读结果。

```yaml
# choreography.<场景>.bend.move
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
| `art.<场景>.nodes.<对象>` | `clip` 是以局部轴心为原点的 SVG 路径。`matte` 引用本场独立二维物件的 alpha，可加 `invert_matte: true`。遮罩源不单独显示，不能嵌套或用作视觉焦点。 |
| `choreography.<场景>.<事件>.move` | `reveal: true` 可揭示路径、矩形、椭圆与文字。`drawing` 为数组，按从 0 开始的 `part` 索引绑定部件。路径支持 `trim_start: [0, 0.2]`、`trim_end: [0.3, 1]` 和 `morph`。目标路径需要与原路径的命令及坐标数量逐段一致，圆弧先转三次曲线。`stroke_width: [2, 6]` 调描边宽度，`dash_offset: [0, 24]` 配合材质的 `dash: [8, 4]`。 |
| `move.emitter` | 如 `{seed: 7, count: 24, lifetime: 0.45, duration: 0.1, anchor: [0.5, 0], speed: [90, 180], spread: 120, gravity: 450, turbulence: 8, colors: ["#FDBC47"], shape: spark}`。从运动窗口开始发射，可用秒数 `offset` 微调。支持 disc、spark、trail、confetti。每粒保留发射时的世界位置，按图层绘制。 |
| `direction.treatments.<场景>.style` | `shutter: {angle: 180, samples: 5}` 在快门时间内多次求解相机和主体并合成，限制在当前镜头内。每镜可覆盖，支持 2 至 16 个样本。成本随样本数增加，默认关闭。 |
| `style.transition` 或 `shots[].transition` | 前者用于场景入场，后者用于镜头切换。例如 `{kind: wipe, direction: left, duration: 0.32}`。iris 可指定归一化中心，mask 需要围绕原点、展开后能覆盖画幅的闭合 `path`。shape_match 用 `source` 与 `target` 两物体的投影框对位并开圆形遮罩。转场保持上一镜末态，下一镜继续运动，需要前一镜且不能同时使用相机 blend。 |
| `style.materials.<材质>` | 阴影可指定 `shadow_color`。二维渐变可用 `gradient: {kind: radial, radius: 76, stops: [{offset: 0, color: "#FFFCE0"}, {offset: 0.6, color: "#FFDD75"}, {offset: 1, color: "#F79843"}]}`。linear 要提供不同的局部坐标 `start` 和 `end`。 |
| `style.vignette`、`style.lut` | 暗角强度 0 至 1。调色使用项目内的标准化 3D `.cube` 文件，每轴 2 至 64 点。 |

### 事件音效、节拍与母版

```yaml
# events.<场景>
grid: {bpm: 100, origin: 0, beats: {cue1: 2, accent: 3.5}}
sounds:
  - {event: drop, edge: contact, asset: assets/hit.wav, gain: 0.8}
```

`staging` 按名称引用节拍。上例的 cue1 位于全片 1.2 秒，不能与 cues 或 narration 重名。音效按实际动作时间与可选的外部混音叠加，48 kHz 混音后限幅。需要音量驱动时，给二维节点加 `reactive: {asset: assets/hit.wav, offset: 2.2, channel: scale, gain: 0.5, smoothing: 0.05}`。offset 为素材开始的全片秒数，包络每秒计算 60 次，也可驱动 opacity。该设置只驱动画面，声音需单独加入 sounds 或混音。音频和 LUT 须为项目允许使用的 assets 本地素材，修改素材后重新提交 blocking。

```bash
python -m lib.production animation myfilm master --fps 30 --profile prores4444 --supersample 2
```

`master` 与 `final` 支持 h264（默认）、prores422（HQ）和 prores4444。需要透明底时，同时设置 `style.transparent: true` 并移除铺满画面的不透明背景物件。ProRes 有声输出使用 24 位 PCM。超采样支持 1、2、3 倍，内部画布最多约 3355 万像素。浏览器合成源仍是 8 位，封装为 ProRes 不会增加源画面的色深。
