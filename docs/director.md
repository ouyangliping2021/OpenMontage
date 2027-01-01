# Direct 导演模式

在新影片的分场表顶层写 `workflow: director`。适合需要研究参考片、统一全片美术、先看预演再渲染的项目。省略时仍走[标准 Direct](direct.md)。同一个项目保留原工作流。导演模式沿用 Auto 2.0 的 `compose`、项目权限、预算、素材和交付审批。

宿主 AI 阅读当前 Skill、制定创意决策、选择渲染器、查看实际画面并提交带时间码的意见。Python 负责编译、测量、生成文件和校验版本。它不会调用第二个模型或替人签字。若客户端无法观看视频，应转交能播放证据的审看者。不要根据 JSON、程序退出码或截图代替动态审看。

成片已完成时，使用[局部修改](revisions.md)修订指定场景、帧或画面区域。原始交付和审看记录继续保留。

## 宣传片的导演流程

在 Codex 中可以直接说「使用导演模式，制作一支关于岳麓山的文旅宣传片，采用 promo 流程」。新项目分场表与 `workflow: director` 同级写 `director_profile: promo`。省略时，首次建片会识别 `production.request` 中的「宣传片」「宣传短片」「文旅宣传」和常见英文表述。若描述只是在提及宣传片，建片时显式选 `general`。续做、改分场沿用原设置，旧片默认 `general`。

1. 用 [宣传片导演](../skills/director/promotional-direction.md) 明确希望观众记住的细节和看完后的行动。在 `research.landmarks` 标出可辨认的建筑、地貌、植物或物件。每项绑定场景、主体和来源时间。没有参考资料时用 `assumption` 标出待核实之处。分析器从已授权的本地参考抽取邻近采样帧的构图和色彩数据，建筑比例、地点真伪和转化方式由作者核实。
2. 在 `direction` 输入中填写作者和 [叙事设计](../skills/director/narrative.md)。按全片顺序为各场安排意图、情绪强度与揭示的信息。跨场母题至少出现两场，单场影片只需一次。每对相邻场均需一条连接。除声音和对比剪辑外，在 `causality` 的入场节点 `after` 引用上场事件节点。动作、图形、遮挡和视线匹配还需在入场 `camera_plan.cuts` 声明同类的第 0 拍切点。
3. 用 `query --scene KEY` 查看本场研究、母题和交接要求。提交设计前核对节点实际可见，查看 `research/` 下的 `landmark_features.json`、`architecture_study.json`、`geography.json`、`visual_identity.json` 和 `reference_analysis.json`。在 `direction/` 下查看 `narrative_arc.json`、`emotional_curve.json`、`visual_motifs.json` 和 `scene_connections.json`。
4. 按 [剪辑](../skills/director/editing.md) 检查预演与实片。全片完成连续性检查后，先提交独立初看，再对照创意目标终审。下文给出两个关卡的输入。

例如，把以下字段分别补入两场旅行片的研究和创意简报。示例中的节点、创作者标识和假设需用本片实际资料替换。

```yaml
# research 文件
landmarks:
  - scene: approach
    subject: eave
    kind: architecture
    feature: 从林隙里先看见檐角，再看见立柱
    treatment: 用近景枝叶遮挡主体下缘
    assumption: 进山步道能从这个方向看到檐角，待现场照片核实
```

```yaml
# direction 文件
author: travel-team
story:
  concept: 跟一片枫叶走出林荫
  opening_promise: 林隙里的红色来自哪里
  payoff: 从一片叶子拉开到整片秋林
  beats:
    - {scene: approach, purpose: 寻找, emotion: 好奇, intensity: 0.3, reveal: 檐边落叶}
    - {scene: summit, purpose: 抵达, emotion: 开阔, intensity: 0.9, reveal: 满山秋色}
  motifs:
    - {id: red, meaning: 由近及远的红, appearances: {approach: leaf, summit: canopy}}
  connections:
    - {outgoing: approach, incoming: summit, kind: graphic, motif: red, reason: 用叶缘轮廓接山脊}
```

## 从三秒示例开始

按[安装说明](direct.md)准备 Python、Node、Chromium 和 FFmpeg。在仓库根目录执行 `make install-dev install-animation` 并激活虚拟环境。旧环境需更新 `requirements.txt` 中的 OpenCV。下面的命令使用原创机械示例，不需要网络素材或模型密钥。

```bash
python -m lib.production direct wheel-study plan examples/production/director.yaml
python -m lib.production direct wheel-study research examples/director/research.yaml
python -m lib.production direct wheel-study direction examples/director/direction.yaml
python -m lib.production direct wheel-study style examples/director/style.yaml
python -m lib.production direct wheel-study color examples/director/color.yaml
python -m lib.production direct wheel-study causality examples/director/causality.yaml
python -m examples.pixijs.relay | python -m lib.production direct wheel-study design -
python -m lib.production direct wheel-study storyboard
python -m lib.production direct wheel-study animatic
python -m lib.production direct wheel-study status
```

在 `projects/wheel-study/artifacts/` 下打开 `storyboard/storyboard.pdf` 与 `animatic/full_film.mp4`。用 `python -m backlot open wheel-study` 可在同一个工作台审看。命令只推进一步。中断后读取 `status`，按 `next` 和 `skills` 继续。每次审看使用本次返回的 `scope`、`id` 与 `revision`，由审看者填写实际观察。

| 当前操作 | 主要产物（相对 artifacts） | 决策 |
| --- | --- | --- |
| `research FILE` | `research/reference_board.png`、`reference/来源ID/` | 核对来源、许可、时间点和要转化的原则 |
| `direction FILE` | `direction/creative_brief.json`、`visual_strategy.json` | 明确观众会学会判断什么，说明为何舍弃其他处理 |
| `style FILE`、`color FILE` | `art_direction/style_bible.json`、`color_script.png`、`contrast_report.json` | 统一造型、文字、材质、光照、运动和色值 |
| `causality FILE` | `direction/causal_graph.svg`、`visual_explanation.json` | 排除逻辑环和先果后因，绑定本场真实动作 |
| `design FILE` | `scenes/场景ID/design.json` | 保存单场设计，验证时间轴、摄影机和所选渲染器 |
| `storyboard` | `storyboard/`、各场 `storyboard.svg`、`camera_plan.json`、`camera_paths.svg`、`framing_proof.json` | 按全片和局部时钟检查主体、构图、镜头目的与轴线 |
| `animatic` → `review FILE` | `animatic/full_film.mp4`、各场 `animatic.mp4` | 先静音看因果，再带已有混音检查节奏。代理画面简化了材质、几何和特效 |
| `style-frames --scene relay` → `review FILE` | `art_direction/style_frames/relay/` | 用最终渲染引擎出关键帧，查看对应遮挡掩码和可见比例。先完成各场风格审看 |
| `render --scene relay` → `inspect --scene relay` → `review FILE` | `scenes/relay/movie.mp4`、`timing.json`、`sheet.png`、`quality.json` | 播放本场，核对实际动作和解码后抽帧。按场重复 |
| `continuity` → `review FILE` | `review/movie.mp4`、`continuity_report.json`、`quality_report.json`、多场 `cuts.png` | 对照每个切点真实出入帧，播放整片，核对声音 |
| `finish` | `delivery.json`、项目的 `renders/final.mp4` | 导出与已审看剪辑相同的字节，并执行已有交付校验。ProRes 使用 MOV |

## 在同一个项目内试画

一部片只使用一个项目 ID。把构建脚本、可复用构件、设计草稿放在该项目下，例如 `projects/wheel-study/src/`。完成 `causality` 后可以先试一场，其他场景可以还没写完。试画使用本片的色彩、构图、因果约束和原生渲染引擎。把通过试画的源设计交给 `design`，再按正常流程生成全片分镜并审看。

```bash
python -m examples.pixijs.relay | python -m lib.production direct wheel-study preview -
python -m examples.pixijs.relay | python -m lib.production direct wheel-study preview - --at 1.25
python -m examples.pixijs.relay | python -m lib.production direct wheel-study preview - --clip
```

也可用 `preview draft.json` 读取单场文件。已有正式设计时，用 `preview --scene relay --at 0.5 1.5` 读取已保存版本。默认抽取首、中、尾三帧。指定单个时间时输出原尺寸 PNG，多个时间时输出联系表。需要看运动时再加 `--clip` 生成静音 H.264 片段。若计划限定了操作，静帧需要 `stills`，片段需要 `preview`。试画计入本项目的调用预算。

结果写在 `artifacts/previews/场景ID/`。相同类型的试画更新同一份 `sheet.png` 或 `movie.mp4`，各自的 JSON 记录编译与渲染用时、缓存命中等信息。试画不会提交草稿、替换正式设计、批准审看或推进项目。大量路径和字形数据留在文件中，调试时只读取相关字段和对应画面。

## 草稿检查、局部查询与耗时

完成 `causality` 后，先按场取色板和约束。草稿在磁盘上生成，命令返回有限的摘要。

```bash
python -m lib.production direct wheel-study query --scene relay
python -m examples.director.cuts | python -m lib.production direct wheel-study preflight -
python -m examples.director.cuts | python -m lib.production direct wheel-study preflight - --pixels
python -m examples.director.cuts | python -m lib.production direct wheel-study design -
python -m lib.production direct wheel-study query --scene relay --node wheel
python -m lib.production direct wheel-study summary
```

- 默认 `preflight` 不开浏览器。先应用色彩脚本，再核对填色、渐变、描边、阴影、材质、空间图层、父子层、字幕和焦点。检查失败时读取 `ok: false` 和 `error`，一次最多报告 12 个静态问题。提交 `design` 或 `repair` 也会执行检查。
- `camera_plan.captions` 接受字幕节点 ID 列表，可标记轮廓字。文字部件自动纳入投影检查。使用节拍位置和带字场景的最后一帧检查安全边距、透明度和前后遮挡。检查使用投影包围盒，无法由包围盒判断字形的实际遮挡面积。用 `warning_count` 和前 12 条 `warnings` 定位需看的画面。
- 需要像素证据时用 `preflight FILE --pixels` 或 `preflight --scene relay --pixels`。使用正式超采样设置，逐节拍测量焦点可见像素和占比。低于 20% 提示复核。该操作使用静帧权限和一次调用预算，结果写入本场预览目录。原生风格帧可复用相同内容的缓存，仍须审看。
- `query` 给出本场颜色和已保存设计的大小、节拍、节点、事件与手动镜头摘要。加 `--node` 查看单个对象的层、位置、父节点和材质。不要把大段路径或设计 JSON 带回对话。
- `summary` 与 `artifacts/director/summary.json` 给出已设计场数、缺失场、上一次返回的下一步、分阶段操作用时和最近四次记录。数据库的 `director_time` 事件记录操作结束时间、实际用时、结果及分镜或预演的重建数、命中数。计时覆盖本地 Direct 制作命令，不含宿主思考、外部模型调用、人工审看或进程启动。恢复时用 `status` 校验当前有效证据。

### 区分工具耗时和模型开销

`summary` 中 `elapsed_seconds` 是首个已记录操作开始到最近一个操作结束的时间跨度，包含期间等待。`tool_seconds` 是命令用时之和，`per_scene` 归集带场景 ID 的命令，`last_errors` 保留最近失败原因。已生成分镜但缺少总混音时，下一步仍为 `animatic`，`blocked_by` 提示缺失文件。补齐文件后直接继续。

只有宿主提供真实计量时才执行 `python -m lib.production direct ID host-usage usage.json`。每次调用独立的 `event_id`，同一条记录重复提交只统计一次，冲突会报错。格式示例为 `{"event_id":"call-42","operation":"design","scene":"relay","input_tokens":900,"cached_input_tokens":600,"output_tokens":120,"seconds":4.2}`。缓存输入已包含在输入总量中。未上报时 `host` 为 `null`。宿主统计与工具计时可能重叠，分别查看。

### 固定字幕、初始状态和连接点

在单场设计中按需加入以下约束。用 `python -m lib.production director-schema constraints` 查看完整结构。

```yaml
camera_plan:
  captions: [title]
  intents: [{start: 0, move: rise}, {start: 0, move: pull}]
constraints:
  initial: {bell: still, ring_wave: hidden}
  hidden_until: {ring_wave: ring}
  contacts:
    - {subject: bell, support: hanger, kind: suspended, start: 0, tolerance: 2}
```

- 在 `captions` 显式声明独立的平面节点。机位移动、变焦、滚转和切镜均保持屏幕坐标，节点自身的动画仍然生效。不要把字幕挂在物体上或作为跟拍和取景目标。场景内切点的相邻两帧字幕跳位超过 2 像素或角度变化超过 0.1 度会进入复核。未声明的场景文字仍随世界移动。
- `initial` 支持 `visible`、`hidden` 和 `still`。前两者检查首帧投影，静止检查前两帧世界姿态。`hidden_until` 逐帧检查指定事件开始前的投影。延迟发生、放大后渐隐的反应特效若在首帧就可见，也会提示核对。遮挡需结合原生掩码复核。
- `contacts` 用节拍索引指定含两端的区间，省略 `end` 检查到场尾。逐帧和节拍检查世界坐标包围盒间距，`suspended` 还比较主体顶部和支撑物底部。铰链可成对给出相对两物体枢轴的局部三维 `anchor`、`socket`，用接点距离取代上下边比较。容差用场景单位。程序化车削体和管道使用 Three.js 实际网格顶点。检查适用于基础实体与程序化实体，无法证明任意曲面精确接触。glTF 在原生预览中查看边界。未声明的可疑悬空只提示复核。
- `intents` 对照解算后镜头的起、中、末采样和跟拍目标。明确要求与实际不符会拦截设计。手动机位可用 `center: [240, 145]`、`end_center: [240, 135]`、`zoom: 1.05`、`end_zoom: 1`、`hold: 0.2` 实现上升、拉远后停住。移动与变焦共用 `zoom_ease`。不要同时设置跟拍目标。识别到的文字意图、景别偏差、重复运镜和旁白停顿进入复核。

## 分镜和动态预演的复用

分场表顶层可设置 `proxy_quality`。默认为 `fast`，长边上限 360 像素，动态预演按约 12 次/秒取样，另取切点和节拍前后帧及最后一帧，中间帧沿用上次图像。代理球体使用 8 × 5 网格。检查快速运动时改为 `full`，长边上限 480 像素，逐帧采样，球体使用 16 × 10 网格。两种代理都按影片原帧率编码，使用相同的声音时间轴。正式画面使用完整几何。改变精度时用原项目 ID 重新提交分场表。

本项目的 `.director-cache/` 按场保存编译结果、切点测量、分镜和预演。两种代理精度独立保存。读取时校验引擎、场景输入、关联素材、缓存文件与执行回执。每个场景的每档精度保留最近一个版本。单场改动后仍运行 `storyboard` 和 `animatic`，只生成缺失或过期的场，重新计算全片时间、汇总分镜、组装混音并生成新审看证据。仅换总混音时可以直接重组预演。分场表和 `storyboard/storyboard.json` 使用全片时间，单场预览和面板使用场内秒数。

## 运镜与剪辑

[可运行示例](../examples/director/cuts.py)沿用上面的三秒项目，接触前推近滚动圆盘，接触时切到相近大小的转轮，结尾稳住镜头。以下字段写在单场设计中。

```yaml
camera_plan:
  coverage:
    - {start: 0, size: wide}
    - {start: 1, size: close}
  cuts:
    - {start: 1, kind: graphic, outgoing: ball, incoming: wheel, reason: 两个圆形在接触时交接}
```

`coverage` 绑定手动镜头的起始节拍。用 `target` 选主体，用 `wide / medium / close / extreme-close` 选择景别。初始缩放根据对象设计尺寸和画布计算，标称占比依次为 22%、45%、78%、125%，旋转和透视会改变实际画幅。极特写允许有意裁切。选用该控制时移除自动保护列表 `keep`。

同一个位置可改填 `observer` 用于主观镜头。平面场景使用跟随和构图偏移。三维场景在对应的 `layout.shots[]` 指定相机眼点相对于观察者的世界坐标偏移 `eye_offset: [x, y, z]`，用俯仰和偏航看向目标。眼点到最近几何体要留出近裁剪空间。用 `end_zoom` 设置推进或拉远终点，`zoom_ease` 可选 `in / out / smooth / linear`。例如 `hold: 0.45` 让摄像机在末尾停留 0.45 秒，物体动作继续。停留时间需短于镜头扣除混合后的时长，且不能和 `keep` 同用。

| 切点意图 | 创作方法 | 分镜测量 |
| --- | --- | --- |
| `motion` | 用 `cut_on` 对准动作事件，在同一方向接运动 | 屏幕速度、方向余弦与位置变化 |
| `graphic` | 调整两个轮廓的位置和大小。场内可加 `transition_seconds` 使用原生形状匹配过渡 | 中心距离和投影尺寸差 |
| `eyeline` | 给出 `gaze: [0.7, 0.4]` 等归一化视线落点 | 入镜主体与落点的距离 |
| `occlusion` | 让近景物件真实掠过镜头，在遮满时切换 | 出镜末帧的图层、不透明度和包围盒覆盖率 |

`cuts[].start` 对应目标镜头起始节拍。第 0 拍表示从上一场切入，跨场采用直接剪切。显式匹配使用实际渲染帧时刻的投影。其余切点记录机位起止的焦点变化。读 `storyboard/edit_list.json` 和 `edit_review` 的时间提示，结合原生动态画面判断。预演会简化原生材质和过渡效果。

要让声音先于画面进入，在入场的 `events.sounds` 里绑定事件、音效资产和负偏移，例如 `{event: roll, edge: start, asset: assets/audio/door.wav, offset: -0.25}`。在全片时间 3 秒处开场、事件在场内第 0 秒开始时，声音会在 2.75 秒进入。不得早于全片起点。单场预览静音，需在合成预演和交付剪辑中检查听感。

## 交付审看与局部修复

连续性报告中的 `check: true` 表示该切点需要复核。触发条件是归一化焦点位移超过 0.28 或两帧平均 RGB 颜色距离超过 70。先看切点前后动态片段，说明色彩或视线变化的目的，再记录保留理由或返修意见。抽帧、波形和响度测量各有用途，声音观感需要实际试听。

预演和终审状态只内联前 12 个问题。读取 `check_list` 指向的完整清单，结合 `storyboard/camera_audit.json`、单场 `audit.json` 与实际播放逐项处理。Backlot 的 Camera 页可查看证据，Delivery 页可从问题前半秒开始定位。通过审看时，`decisions` 必须覆盖每个问题的当前 ID，例如 `{check: cut-2, decision: keep, reason: 视线落在同一处红叶，换色标志走出林荫}`。若需 `revise`，退回并填写带时间的 `fix`。通过终审时还须核实并提交 `facts` 中的镜头数 `shots`、显式字幕节点数 `captions` 和旁白段数 `sections`。一个字幕节点可以有多个文字部件。

宣传片在 `continuity` 后先进入 `scope: blind`。协调人只给未接触创作过程的审看者提供本版影片、`review/first_viewing.json` 中的中性问题和版本标识。不要共享工作台、制作会话或先前结论。按[独立初看](../skills/director/first-viewing.md)填写 `first_viewing`，包含 `reviewer`、`independent: true`、`recall` 列表、`experience` 和 `unclear`。程序校验声明和作者标识，隔离及真实观看由协调人确认。缺少独立观众时保留待审状态。初看通过后再按[创意终审](../skills/director/creative-review.md)提交 `scope: cut`，在 `assessment` 分别记录 `art`、`editing`、`technical` 和 `audience`。这两次都用 `id: film` 和全片时间，各自使用刚返回的版本。

下例展示退回意见的格式。只对实际观察到的问题填写。全片 `animatic`、`cut` 使用 `id: film` 和全片秒数。`style-frames`、`scene` 使用场景 ID 和场内秒数。时间范围包含起点，不含终点。通过时写 `accepted: true` 并去掉已解决的 `fix`。可以保留 `note`。旧版本、遗漏具体修复建议的退回或带未解决问题的通过都会被拒绝。

```yaml
scope: scene
id: relay
revision: "<复制 status 给出的 revision>"
accepted: false
at: 1.08
observation: 两轮刚接触时，轴线上出现第三个亮点，容易被看成方向标记。
findings:
  - at: 1.08
    severity: fix
    category: color
    symptom: 导轨反光与偏心标记亮度相近。
    correction: 压低导轨明度，保持轮缘和轨道位置。
```

用 `python -m lib.production direct wheel-study review review.yaml` 提交。退回时 `status` 指向具体场景。可重新提交该场完整 `design`，也可对当前退回版本用 `repair FILE` 替换指定字段。路径由现有键和从零开始的数组下标组成，所有替换在一次提交中校验。不能改场景 ID。若色彩脚本已覆盖某材质，应修改 `color` 文件。

```yaml
id: relay
revision: "<当前退回版本>"
changes:
  - path: [direction, treatments, relay, style, materials, rail, fill]
    value: "#112338"
```

该示例只说明补丁结构。实际改色需保证导轨与背景能区分。再次按 `status` 生成全片分镜和预演，检查受影响的风格帧、场景、相邻剪辑和成片。未改动的场景复用现有成片和审看。修改全片简报或风格可能影响所有场景。仅改混音需重新听全片。已渲染两版时用 `compare --scene relay` 查看 `comparison.png` 和变化像素比例。它比较相同场景的两张解码抽帧图，动作时刻改变时需对照 `timing.json`。

Backlot 的 Scene 页可定位播放位置并保存本场意见。意见绑定设计摘要，旧稿意见标注为历史记录。CLI 显示最近的意见。只有 `review` 可以记录审看决定。原有独立审看、人工关卡仍按生产计划执行。

## 参考片、镜头与资产

需要已批准的上游参考分析时，按[参考流程](reference.md)执行，`python -m lib.production status ID` 会给出 `reference` 摘要。要在导演工作台分析本地素材，先规划项目，再把有权分析的文件放在项目的 `assets/`。项目必须允许已有素材，已登记的素材受材料角色限制。示例 `research` 输入如下。

```yaml
question: 切近景时保留哪个静止物能解释转动？
sources:
  - id: bench
    path: assets/bench.mp4
    attribution: 项目组自摄
    rights: 已获内部研究许可
observations:
  - source: bench
    at: 0.8
    evidence: 近景仍保留固定轴，轮缘运动相对于轴心可见。
    retain: 固定一个屏幕参照点。
    change: 用原创双轮结构替代原设备。
```

参考片只用于研究。每段最多一小时，按每秒最多 6 帧、全段最多 480 帧抽样。直方图和像素差提示切点，稀疏光流与仿射拟合估计画面运动，局部对比度重心提示纹理分布。极短镜头、闪光、低纹理和运动主体占满画面时要回看原片。焦点色对比值只针对指定色样。实际可读性看渲染后的边缘、大小和遮挡。没有外部参考时可以写原创观察，省略 `sources`，不要虚构来源。

在已有 Direct 设计中，`direction.treatments` 引用本场。导演模式把统一色板、背景和 `fills` 写进实际编译输入。文字、光照、几何等创意规则仍需作者落实到场景。每个因果节点的 `event` 和 `subject` 必须与该场 `events.steps` 匹配。同场的 `after` 在图上引用节点 ID，在设计中引用动作 ID。跨场边按全片顺序验证。

引擎选择见[逐镜头路由](direct.md)。摄影机沿用原有自动取景和手动机位。可在设计顶层附加 `camera_plan`，用 `axis` 指明期望屏幕方向。下例要求 `layout.shots` 中有起始拍为 0 的手动机位。自动摄影时省略 `lenses`。

```yaml
camera_plan:
  axis: left-to-right
  safe_margin: 0.06
  lenses:
    - start: 0
      sensor_mm: 36
      focal_mm: 50
      motivation: 同时保留两段轨道的交点。
```

针孔相机的初始距离等于画布宽度乘以焦距，再除以传感器宽度和起始变焦倍率。`camera_paths.json` 记录每镜头入、中、出的实际投影、等效焦距和水平视场。保护性取景可能改变有效倍率。`camera_paths.svg` 绘制主体在屏幕上的位置。纯平面场景没有空间视差。

## 接口与验证

```bash
python -m lib.production director-tools
python -m lib.production director-schema causal_graph
python -m lib.production catalog --skill visual_review
python -m lib.production contract motion_analyzer run
python -m pytest tests/lib/test_director.py -q
```

[九个 Skill](../skills/director/) 可通过现有 `catalog`、`packet`、`validate` 使用。`director-tools` 列出 12 项能力对应的 Direct 命令。其中 `shot_analyzer`、`motion_analyzer`、`composition_analyzer`、`palette_analyzer`、`revision_compare` 也是可单独声明的只读工具，返回 `measurements`。使用 `tool` 调用时需列入当前步骤，输入为项目内文件绝对路径 `input_path`，版本对比还需 `after_path`。已有 `visual_qa` 工具继续保留。Direct 的 `inspect` 使用同一套本地像素分析并读取渲染验证数据。会写入项目或渲染的操作由 Direct 负责。若显式限定 `pixijs_compose` 操作，请包括 `stills`、`master`、`final`。

[八份 JSON Schema](../schemas/director/) 由 [Pydantic 协议](../lib/director/contracts.py) 生成。变更后运行 `python -m scripts.director_schemas`，修改目录后运行 `python -m lib.skill_audit > docs/SKILL_COVERAGE.md`。测试使用临时项目，审看记录只验证程序流转。
