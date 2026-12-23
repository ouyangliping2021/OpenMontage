# Auto 原创视频的视觉验收

## 从一条错误的通过记录说起

[《坠入黑洞》旧版](https://github.com/ouyangliping2021/OpenMontage/tree/d5774f72f8c68a32d534d54a5b4263473cd8021c/films/freefall) 的制作包里有 `src/plan.yaml`、`src/criteria.json` 与 `review.json`。三个文件一起看，能复现问题。

- 计划从脚本走到配音，再直接合成。没有一项输入说明哪些内容由光照、机位或人的动作来表现。
- 33 至 61 秒先后讲两种黑洞，却持续复用左侧标题和右侧人物。62 至 72 秒的视角变化也主要靠文字交代。85 秒之后计时器与主体争夺注意力。
- 验收覆盖了物理、字幕、声音和画面运动。能正确复述内容、没有明显技术故障就有机会通过。审查者未被要求为美术、摄影、图形分别指出画面依据。

上一版的验收只能说明已测项目通过。项目内的独立角色可以使用同一种模型，共享审美盲点。真正判断受众反应时仍然值得做真人试映。

## 新项目怎么用

在计划里写下三项可看见的选择。下面的例子针对叙事型科学动画。

```yaml
visual_direction:
  art: 同一束光要在面罩、织物和灯罩上呈现不同质感。检查最弱的暗场。
  camera: 从灯的特写换到黑洞前的远景，再回到同一盏灯。切换后仍能认出人物。
  graphics: 只在比较信号间隔时出现时间标记。缩到手机宽度，读数不遮挡信号。
```

新建 Auto 或 Direct 项目默认采用 1.5，支持以下两档。合成前的关键步骤和深度调研保留独立验收。固定流水线和旧项目继续使用原约定。

| 计划顶层设置 | 观众盲审 | 最终独立评审 | 交付记录 |
| --- | --- | --- | --- |
| 默认 `level: standard` | 关 | 关 | 作者自查和本地校验 |
| Standard 加 `blind_review: true` | 开 | 关 | 匿名观看记录，由主会话核对观众反馈 |
| Standard 加 `final_review: true` | 关 | 开 | 独立评审结论 |
| Standard 同时开启两项 | 开 | 开 | 先看匿名成片，再独立评审 |
| `level: pro` | 强制开 | 强制开 | 独立定标、制作、盲审和终审 |

运行 `python -m lib.production status 项目名 --brief` 查看合成阶段实际的 `level`、`blind` 和 `final_review`。Standard 默认返回 `review: local`。将合成标为关键步骤不会打开已关闭的评审。需要盲审或终审时按[宿主派发协议](../skills/meta/multi-agent-orchestration.md)提交实帧检查记录。以下示例采用默认设置。

高风险动作先试做短片段，检查最空、最密的两帧。观察主体和背景能否分开、动作前因后果是否清楚、缩小时信息是否可读。作者在制作中解决这些问题。程序检查导出文件、素材和实帧记录是否一致，无法判断观众是否看懂了。

## 从空画布开始的一镜示例

使用代码创作、生成式创作或明确的绘制和动画技能时，查看 `status` 的 `artwork` 和 `skill_contracts`。五项能力由当前作者在同一份任务内执行，不增加阶段、工具权限或审核人数。只剪辑现有素材的项目无需制作画板。

以[果园杠杆](../examples/visual-direction/lever.html)为例，离支点更远如何影响结果？用一个固定支点、一只大小不变的小鸟和一颗梨来演示。打开示例 HTML 可以看完整动作。这里展示定性关系，没有刻度数值或定量力矩模拟。不要将这套场景套用到所有主题。

| 创作任务 | 在这个镜头里如何做 | 检查方法 |
| --- | --- | --- |
| `scene_design` | 用果园木梁承载比较。先让观众看到支点和横梁另一端 | 去掉文案，找出原因、落点和结果 |
| `illustration` | 圆底红梨对照蓝鸟尖尾，脚和横梁分别绘制 | 缩小看轮廓，放大看接触 |
| `spatial_layout` | 支点固定，给鸟的移动和梁的两个极限位置留空间 | 看布局框、前景遮挡和右端余量 |
| `staging` | 先看低处的梨，后看脚步，最后让视线回到升起的梨 | 静音检查焦点交接和同一物件的状态 |
| `render_study` | 用真实导出的帧对照预想位置 | 修正喙与山脊的切线，按相同时间再看 |

## 代码动画必须逐场执行

新建 Auto 代码动画时，Standard 和 Pro 均按以下顺序执行。查看 `artwork.per_scene` 和 `visual.next`。查看 `artwork.stage` 确定首次制作完整动画的步骤。单独设置了 `build` 时，在这里完成第 1 至 11 步，`compose` 负责按已验收的工程导出。只有 `compose` 时就在其中按顺序制作。已封存的 1.4 项目按旧规则继续，使用新规则需新建项目。

先完成脚本、实测配音和风格确认。风格样片只画静帧，放在 `composition/` 以外。启动导演步骤时，程序写入 `artifacts/director.json`，包含上游检查点、制作顺序和验收目标。给导演原样传递任务，逐步提交，禁止先写全片时间轴后补设计。

| 顺序 | 输入 | 检查重点 |
| --- | --- | --- |
| 1. `scenes` | 标准分镜表 | 全片从零开始连续覆盖。每场有独立 ID、可见事件和观众应当理解的含义 |
| 2. `direction` | 全片美术方向 | 调色板、轮廓语言、材质与光源如何贯穿全片 |
| 3. `sets` | 逐场布景和造型 | 什么环境使动作成立，每件物体的用途、原创设计、支撑关系 |
| 4. `layout` | 镜头与像素布局 | 每个对象的左、上、宽、高，前后层级和动作净空 |
| 5. `staging` | 视线与场面调度 | 每场选 3 到 24 个全片绝对时刻，写焦点、动作、引导线索、结果状态和连续性 |
| 6. `motion` | 动作轨道 | 轴心、约束、各姿势的位置、旋转角度、透明度、到下一姿势的缓动 |
| 7. `keyframes` | 逐拍渲染美术关键帧 | 每个时刻一张目标尺寸的实际静帧，先看美术再制作完整动画 |
| 8. `inspect` | 逐场静帧自查 | 缩小看焦点，放大看轮廓、光影、遮挡与接触，写下观察和处理决定 |
| 9. `sources` | 动画入口及所有本地依赖 | 静帧自查通过后使用生成的轨道制作动画，登记入口、模块和素材 |
| 10. `preview` | 全长动态预览 | 允许降低分辨率和帧率。检查时长、画幅、与已看关键帧的差异及拍间变化 |
| 11. `ready` | 逐场动态自查 | 静音原速看因果和衔接，逐帧看最难的接触动作，记录观察和决定 |
| 最终渲染与 `proof` | 新成片 | 逐场解码，对照布局和关键帧，每个导出版本都要检查 |

在 `artifacts/scene_plan.json` 的 `metadata.visual_design` 下按场景 ID 找到 `artifacts/scenes/<ID>.json`。动作设计完成后，该文件包含美术方向、布景、布局、镜头、调度与动作轨道。共享美术方向在 `artifacts/art_direction.json`，分步记录在 `artifacts/visual/`。例如七个场景各选三拍，至少需要 21 张真实关键帧，成片也要在这 21 个时刻逐场取帧。

每场在 `sets.subjects` 标出叙事主体，`motion.actions` 至少设计一个有原因和结果的主体动作。选择主体上可辨认的色块，以未旋转布局框内的归一化坐标登记。旋转要有两个分开的色块。程序按轴心、角度和位置推算色块位置，在关键帧、动态预览和成片中检查。着陆、分离等动作再声明 `relation`，检查两处锚点和实际接触面的颜色。连续镜头用 `staging.carry` 指出需要精确继承位置与姿态的对象。参见[动作约束示例](visual-workflow.md#plan-and-test-visible-actions)。

HyperFrames 使用 `artifacts/visual/timeline.js`，按全片秒数调用 `OMTimeline.sample(sceneId, seconds)`，用 `OMTimeline.place(group, pose, width, height)` 驱动 SVG 组。Python 使用 `artifacts/visual/timeline.json` 和 `pose_at`。登记的源码或美术输入改动后，后续验收失效。分开制作时，`composition.entry` 必须与登记的项目相对入口路径一致。

预览已经是带最终音轨的全质量文件时，在提交预览时显式设置 `master: true`，通过动态自查后直接对原路径做 `proof`。普通预览复制改名会被拒绝。交付后用 `status ID --brief` 的 `delivery` 核对路径和 SHA-256。

## 复现果园示例

从仓库根目录运行。示例需要 Python Playwright、Chromium、FFmpeg 和 ffprobe。下面按顺序提交[已写好的示例设计](../examples/visual-direction/steps)，正式创作应逐步设计，依据每一步返回的结果继续。用 `python -m lib.production status orchard --brief` 查看进度。

```bash
export PYTHONPATH=.
D=examples/visual-direction
P=${OPENMONTAGE_PROJECTS_DIR:-projects}/orchard
S=$P/artifacts/scenes/lever.json
python -m lib.production init orchard --plan "$D/plan.yaml"
python -m lib.production start orchard
for phase in scenes direction sets layout staging motion
do
  python -m lib.production visual orchard "$phase" "$D/steps/$phase.yaml" || break
done
```

打开 `motion` 返回的布局图。示例横梁的中心被支点覆盖，正是连接处。确认两端有活动空间后再绘制。示例用 `lib.visual_workflow.pose_at` 采样横梁的旋转角度，鸟脚步态和梨与横梁的连接由 HTML 绘图代码控制。

```bash
mkdir -p "$P/src"
cp "$D/lever.html" "$D/render.py" "$P/src/"
python "$P/src/render.py" --scene "$S" --stills "$P/artifacts/keyframes/lever"
python -m lib.production visual orchard keyframes "$D/steps/keyframes.yaml"
```

打开五张 PNG。根据看到的画面写 `inspect.yaml`，每场一条，如 `lever: <哪一拍有遮挡风险、实际观察和决定>`。执行后才能提交动态预览。通过受管合成工具渲染预览时传入 `visual_purpose: preview`。

```bash
python -m lib.production visual orchard inspect inspect.yaml
cp "$D/animate.py" "$P/src/"
python -m lib.production visual orchard sources "$D/steps/sources.yaml"
python "$P/src/animate.py" --preview "$P/renders/preview.mp4"
python -m lib.production visual orchard preview "$D/steps/preview.yaml"
```

看动态预览，核对鸟脚先移动、横梁随后翻转、梨升起后是否有足够停留时间。用同样格式在 `ready.yaml` 记录每场动态观察。修正时从最早改变的工序重新提交，其后记录自动失效。示例脚本要求新的输出路径，返工请保留旧版并更新路径。

```bash
python -m lib.production visual orchard ready ready.yaml
python "$P/src/animate.py" "$P/renders/cut.mp4"
python -m lib.production visual orchard proof renders/cut.mp4
```

打开返回的 `sheet`、`frames` 和成片。每组上方是实际画面，下方为灰度图叠加作者设计的布局框。自动检查依赖文件摘要、时间、主体色块位置和缩略图差异，微小动作可能漏检，无关运动也可能通过。程序无法判断审美、确认作者认真看过画面或限制独立运行的外部脚本。

默认 Standard 的 `save.yaml` 示例如下。按输出路径、场景 ID 两层组织自查记录，观察条数与该场的拍数一致。Pro 及启用了盲审或终审的 Standard 使用同样的两层结构，通过 `run.submit(director, artifacts, artwork=studies)` 提交。独立评审每项通过的视觉检查均需覆盖各版本的每场取帧时间。

```yaml
stage: compose
status: completed
artifacts:
  render_report:
    version: "1.0"
    outputs:
      - {path: renders/cut.mp4, format: mp4, resolution: 1920x1080, duration_seconds: 7}
    metadata:
      artwork:
        renders/cut.mp4:
          lever:
            proof: <本次返回的 lever.proof>
            observations: [梨压低左端, 鸟走过数个刻度, 鸟喙仍在画内, 横梁绕固定支点转动, 梨在高处停住]
            weakest: 3
            decision: 支点遮住横梁中心，但两端都清晰可见，保留这个连接关系。
```

`weakest` 从 0 计数。若有修正，在同一条记录补充 `previous`（修改前的 proof）和 `correction`（改了什么）。两次检查须包含同一时刻且对应帧确实变化。媒体摘要、画板、原始帧与拼图保存在项目的 `artwork/` 下。

运行 `python -m lib.production save orchard save.yaml`。本例直接返回 `finished`。如果计划有人工确认点，先保存 `awaiting_human`，获得确认后用相同内容提交 `completed` 和 `human_approved: true`。文件损坏、导出规格不符或实帧记录过期时，检查并修正对应输出后再保存。无需填写 `final_review` 或独立评审结论。

## 单次派发

对计划内的评审，宿主在每次派发前调用 `lib.execution_limits.reserve`，按[宿主协议](../skills/meta/adaptive-production.md#costs-and-stops)使用角色名。每阶段每种计划内的验收角色只派发一次，独立单元按单元名计。全部输出版本合并检查。换任务 ID、提高重试编号或进程重启都不能释放同一派发记录。不要为作者自查额外开评审。
若中断，恢复已有任务和记录。缺证据或拒绝交付时保留结论并暂停，不自动新开一轮。用户明确授权后才允许有界追加。客户端在 Python 协议之外自行调用模型的行为，项目无法拦截。
