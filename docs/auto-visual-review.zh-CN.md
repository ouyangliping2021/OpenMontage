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

早期 1.0 版的 standard 和 pro 级 Auto 项目只要使用视觉创作类技能，就会获得默认检查。写入上述字段可定制检查，也可让其他 Auto 或 Direct 项目主动启用。既有项目按原冻结记录复验。单纯修剪素材的 Direct 任务和固定流水线保持原流程。

1. 立项时用 `python -m lib.production status 项目名` 查看 `visual_tests`。对高风险动作先试做一个短片段，另看最空、最密的两帧。把试片暴露的问题与修改结论作为声明的输入传给合成。可用的技能有 `taste`、`cinematography`、`type`、`feasibility_test`。
2. 系统在合成时把三项测试与项目独有的标准一起冻结。观众仅接收匿名媒体和受众描述，不能看到创作目标与测试。
3. 独立审查者查看实际文件，在 `checks` 中分别提交 `visual_art`、`visual_camera` 和 `visual_graphics`。每个通过项都要给出 `evidence` 和 `samples`，后者为含有 `output_path`、`at_seconds`、`observation` 的数组。美术和镜头各至少给每个版本两个不同时刻，图形至少一个。定位到原始输出路径并使用片内秒数。
4. 如果只有读得清楚、没有黑帧之类的证据，不能据此断言镜头设计成立。确实失败填 `fail`，缺证据填 `unknown`，并按已有规则退回。程序约束证据是否齐全，具体审美与叙事效果由审查者判断。

回归用例见 `tests/lib/test_adaptive_production.py` 中的 `test_dispatch_and_actual_export` 与 `test_direction_handoff_and_legacy_plans`。

## 从空画布开始的一镜示例

新建 Auto 计划默认使用 1.1。使用代码创作、生成式创作或明确的绘制和动画技能时，查看 `status` 的 `artwork` 和 `skill_contracts`。五项能力由当前作者在同一份任务内执行，不增加阶段、工具权限或审核人数。只剪辑现有素材的项目无需制作画板。冻结的 1.0 计划保留原流程。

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
python -m lib.production block orchard examples/production/staging.yaml
```

画板的 `canvas` 默认为 1920×1080，按目标分辨率设置。每个对象有用途、造型、支撑、绘制顺序和像素框，框依次为左、上、宽、高。`beats` 选 3 到 24 个有代表性的片内时刻，写明焦点、动作、视觉提示与留下的状态。`move` 只改发生变化的框，后续时刻继承，移出画面用 `null`。裁切或前层物体覆盖焦点中心时，命令在 `inspect` 提醒作者核对，实际遮挡取决于轮廓和透明度。

正式制作按所选运行时执行。单独验证示例可以用下面的本地脚本。它只渲染随附的 HTML，需要 Python Playwright、Chromium、FFmpeg 和 ffprobe。示例使用默认项目目录，已设 `OPENMONTAGE_PROJECTS_DIR` 时按实际位置调整。已有成片可跳过第一条命令。

```bash
python examples/visual-direction/render.py projects/orchard/renders/cut.mp4
python -m lib.production proof orchard renders/cut.mp4 examples/production/staging.yaml
```

打开返回的 `sheet` 和 `frames`。每组上方是缩小的实际画面，下方为灰度图叠加计划框。框来自作者，程序不会自动识别画面里的物体。再按原速观看，检查停顿和接触。发现问题由作者修改源码，另存新版本，重新取帧。已经提交的版本不可替换。

合成提交时把每个原始输出路径映射到相应检查记录。下例中的 `before` 和 `after` 是两次 proof 命令的 JSON 结果。

```python
studies = {
    "renders/cut.mp4": {
        "proof": after["proof"],
        "observations": ["梨压低左端，支点明亮", "鸟喙周围露出天空", "梨上升，横梁右端降低"],
        "weakest": 1,
        "decision": "鸟喙不再与山脊相接，焦点仍在移动的鸟上。",
        "previous": before["proof"],
        "correction": "降低远山，保留鸟脚下的刻度。"
    }
}
run.submit(director, artifacts, artwork=studies)
```

`weakest` 从 0 计数。第一次通过时省略 `previous` 和 `correction`，说明实际测试的风险和保留理由。有修正时须能在上一份检查中找到这个时间点，且相应帧确实变化。每个版本的媒体摘要、画板、原始帧与拼图绑定在项目的 `artwork/` 下。盲看者只拿匿名媒体，审核者拿实际导出和拼图，不会看到作者给出的自评。每个通过的视觉检查需为每个输出至少引用一个对应的 `study_times` 秒数，也可以补充自由选取的时刻。

## 单次派发

1.1 Auto 由宿主在每次派发前调用 `lib.execution_limits.reserve`，按[宿主协议](../skills/meta/adaptive-production.md#costs-and-stops)使用角色名。每阶段每种计划内的验收角色只派发一次，独立单元按单元名计。全部输出版本合并检查。换任务 ID、提高重试编号或进程重启都不能释放同一派发记录。不要为作者自查额外开评审。
若中断，恢复已有任务和记录。缺证据或拒绝交付时保留结论并暂停，不自动新开一轮。用户明确授权后才允许有界追加。客户端在 Python 协议之外自行调用模型的行为，项目无法拦截。
