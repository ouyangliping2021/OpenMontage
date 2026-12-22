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

新建 Auto 或 Direct 项目默认采用 1.3，支持以下两档。合成前的关键步骤和深度调研保留独立验收。固定流水线和旧项目继续使用原约定。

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

在仓库根目录可先生成布局预览。命令不会调用模型或替你制作影片。

```bash
python -m lib.production init orchard --plan examples/visual-direction/plan.yaml
python -m lib.production start orchard
python -m lib.production block orchard examples/production/staging.yaml
```

画板的 `canvas` 默认为 1920×1080，按目标分辨率设置。每个对象有用途、造型、支撑、绘制顺序和像素框，框依次为左、上、宽、高。`beats` 选 3 到 24 个有代表性的片内时刻，写明焦点、动作、视觉提示与留下的状态。`move` 只改发生变化的框，后续时刻继承，移出画面用 `null`。裁切或前层物体覆盖焦点中心时，命令在 `inspect` 提醒作者核对，实际遮挡取决于轮廓和透明度。

正式制作按所选运行时执行。单独验证示例可以用下面的本地脚本。它只渲染随附的 HTML，需要 Python Playwright、Chromium、FFmpeg 和 ffprobe。示例使用默认项目目录，已设 `OPENMONTAGE_PROJECTS_DIR` 时按实际位置调整。已有成片可跳过第一条命令。

```bash
python examples/visual-direction/render.py projects/orchard/renders/cut.mp4
python -m lib.production proof orchard renders/cut.mp4 examples/production/staging.yaml
```

打开返回的 `sheet` 和 `frames`。每组上方是缩小的实际画面，下方为灰度图叠加计划框。框来自作者，程序不会自动识别画面里的物体。再按原速观看，检查停顿和接触。发现问题由作者修改源码，另存新版本，重新取帧。已经提交的版本不可替换。

合成时保存一份渲染报告，每个输出路径对应一份作者自查记录。以下是示例的 `save.yaml`，实际使用时填入上一步返回的 `proof`，根据看到的画面填写观察。单纯剪辑素材且没有 `artwork` 要求时可省略 `metadata`。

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
          proof: <本次导出的 proof>
          observations: [梨压低左端, 鸟走过数个刻度, 梨升起且支点不动]
          weakest: 1
          decision: 鸟脚和横梁反差较小，鸟身相对刻度的位移仍清楚。
```

`weakest` 从 0 计数。若有修正，在同一条记录补充 `previous`（修改前的 proof）和 `correction`（改了什么）。两次检查须包含同一时刻且对应帧确实变化。媒体摘要、画板、原始帧与拼图保存在项目的 `artwork/` 下。

运行 `python -m lib.production save orchard save.yaml`。本例直接返回 `finished`。如果计划有人工确认点，先保存 `awaiting_human`，获得确认后用相同内容提交 `completed` 和 `human_approved: true`。文件损坏、导出规格不符或实帧记录过期时，检查并修正对应输出后再保存。无需填写 `final_review` 或独立评审结论。

## 单次派发

对计划内的评审，宿主在每次派发前调用 `lib.execution_limits.reserve`，按[宿主协议](../skills/meta/adaptive-production.md#costs-and-stops)使用角色名。每阶段每种计划内的验收角色只派发一次，独立单元按单元名计。全部输出版本合并检查。换任务 ID、提高重试编号或进程重启都不能释放同一派发记录。不要为作者自查额外开评审。
若中断，恢复已有任务和记录。缺证据或拒绝交付时保留结论并暂停，不自动新开一轮。用户明确授权后才允许有界追加。客户端在 Python 协议之外自行调用模型的行为，项目无法拦截。
