# OpenMontage 原子技能、工具操作与局部返工

这版支持在 Auto、Direct 和固定流水线内独立派发、检查、复用和返工一项工作。单元验收独立于项目交付。Auto 和 Direct 的成片验收由计划控制，不要用额外单元重复派发观众盲审或最终独立评审。

## 当前覆盖

| 对象 | 数量 | 实际变化 |
| --- | ---: | --- |
| 通用 Skill | 85 | 包括五项[画面创作与检查能力](auto-visual-review.zh-CN.md) |
| 固定流水线 | 12 | 88 个正式阶段均声明可选的共享技能，继续使用原导演指南 |
| 专属指南 | 103 | 12 份制片、88 份阶段导演、3 份历史案例均保留原文中的专业要求，并增加可单独提取的技法表 |
| 独立技法 | 140 | 每项都绑定一个通用 Skill，有具体做法和拒收条件。沿用该 Skill 的输入、交付字段与返工方法 |
| 注册 Tool | 164 | 工具可以独立调用，保留提供商和原调用名 |
| 可选择操作 | 337 | 每项声明执行参数、最低交付字段、验收方法和返工范围。操作数随注册表变化 |

完整列表见 [SKILL_COVERAGE.md](SKILL_COVERAGE.md)。在仓库根目录运行 `python -m lib.skill_audit` 可重新生成。工具目录给出静态能力，实际可用性取决于本地依赖、账号、模型、权限和预算。

## 六项标准如何落实

| 标准 | 系统行为 |
| --- | --- |
| 独立执行 | 用 `packet` 生成单项创作任务，由宿主 Agent 完成。工具由 `tool` 或 `unit` 调用。可以只取一个技能，无需启动整条固定流水线 |
| 独立复用 | 同一步骤中用 `$from` 引用已通过的输出字段。跨步骤通过计划产物传递 |
| 明确输入输出 | Skill 列出 input_fields 和 fields，操作列出 JSON 输入及结果数据结构。各模型仍有自己的参数约束 |
| 独立验收 | 提交后生成绑定步骤、任务、版本和内容的回执，附带检查项和文件摘要。验收者使用新的任务身份，必须提交证据 |
| 独立返工 | 退回同名任务时写明当前版本。新版本使依赖旧结果的消费者失效，无关分支保留。受项目返工上限约束 |
| 权限与成本 | Auto 和 Direct 可以用 operations 进一步限定工具。执行前检查权限和预计费用，沿用项目预算。未声明操作子集的旧计划沿用原整件工具策略 |

## 快速查看

```bash
python -m lib.production catalog --skill shot_selection
python -m lib.production contract video_compose
python -m lib.production contract video_compose burn_subtitles
python -m lib.production check examples/production/atomic-talking-head.yaml
python -m lib.production check examples/production/atomic-documentary.yaml
```

两个示例计划分别演示 Direct 口播重构图和 Auto 本地纪录片。先按用户的项目设置真实素材路径、目标、验收要求与预算，再初始化。检查示例不会启动模型或渲染。

可以脱离项目单独派发选片任务。例如，选用 `archive_match` 后，制作 Agent 会收到对照地标、年代、运动方向、出处与剪辑余量的要求。验收者会看到拒收条件，避免把语义相似但事件错误的素材当成有效证据。两者都无需读取整份纪录片导演指南。

```bash
python -m lib.production packet shot_selection - --technique archive_match <<'JSON'
{"slot":"片头揭示码头变化","candidates":[{"id":"pier","in":3,"out":7}]}
JSON
```

制作 Agent 需要实际观看素材。下列命令只校验结果结构和片段区间。画面是否符合叙事、年代是否准确等仍需独立判断。

```bash
python -m lib.production validate shot_selection - --technique archive_match <<'JSON'
{"slot_id":"opening","asset_id":"pier","in_seconds":3,"out_seconds":7,"rationale":"转动镜头后可见与历史照片一致的地标"}
JSON
```

## 只取一个专业做法

在 Auto 或 Direct 的步骤内选择。计划会校验技法和 Skill 的对应关系，未声明的技法不能临时替换。省略 `techniques` 时沿用通用技能。固定流水线的导演仍负责原有专业要求，派发单项任务时自动附带本阶段匹配的技法。

```yaml
skills: [shot_selection, rights_check]
techniques:
  shot_selection: archive_match
  rights_check: archive_rights
```

## 哪些工作可以分开做

| 需求 | 可单独执行的操作 | 交付与复用方式 |
| --- | --- | --- |
| 盘点本地音乐 | `music_library.scan` | 返回文件清单，跳过逐首时长探测。用 `audio_probe.run` 检查选中的音轨 |
| 查询已有素材 | `clip_search.stats`、`get` | 只读 JSONL 元数据。即使向量索引尚未建好，也可以按 ID 查资料。统计数量不代表向量可用 |
| 合并已有分析 | `video_analyzer.assemble` | 输入来源标签、按时间排序且互不重叠的镜头，可附已有抽帧与转写。只在内存中组合，跳过联网、下载和抽帧。来源与帧的真实性仍需核对 |
| 分开检测静音和剪辑 | `silence_cutter.mark`、`remove`、`speed_up` | 先验收区间。若检测单元名为 `pauses`，剪辑同一原片时传入 `silences: {$from: pauses.silences}`，变更剪辑参数无需重新检测 |
| 单独预检拼接 | `video_stitch.plan_stitch` | 预检只探测素材，需另行授权 `stitch` 才能输出视频 |
| 图像制作 | `generate`、`edit`、部分提供商的 `precise_edit` 或 `decompose` | 通过 `contract 工具名` 查看可用操作。仅授权生成时不能通过附加参考图触发编辑。Ideogram 的 `quote` 单独询价 |
| 异步视频任务 | `seedance_ark.create`、`query`、`cancel` | 提交、查询、请求取消分别验收。任务编号和排队状态不能代替成片 |

通过 `unit` 执行的工具，以及动态计划显式限定操作的调用，都会检查返回字段。只有供应商名称、计费信息或无关附件的结果无法过关。零条搜索结果、未命中、检测不通过都可能是有效的检查结果，是否满足创作需要另行判断。

已有计划如果曾对拆出生成和编辑的图片工具显式配置 `run`，请在制定新计划时改用对应操作。不要直接改写已冻结的项目文件。未配置操作子集的原生调用仍沿用工具原接口。

## 怎样在项目中操作

在已启动的步骤内使用 `python -m lib.production unit 项目ID 消息文件.yaml`。每次调用读取一条消息，也可以用 `-` 从标准输入读取。下面的身份只是示例，执行时必须使用宿主提供的真实任务 ID。

**1. 开始选片**

```yaml
action: start
unit: pier_pick
actor: director-task-id
skill: shot_selection
inputs:
  slot: opening
  candidates: [{id: pier, in: 3, out: 7}]
```

可以用 `source_files` 补充需追踪内容变化的实际文件。不要在消息内传入服务密钥。避免覆盖原片或历史版本。

**2. 提交结果**

```yaml
action: submit
unit: pier_pick
revision: 1
actor: director-task-id
output:
  slot_id: opening
  asset_id: pier
  in_seconds: 3
  out_seconds: 7
  rationale: 地标出现在片头转动结束处
```

如有文件，用顶层 `files` 列出项目内的实际产物。将返回的验收包交给新的独立验收者。通过 `action: inspect` 加任务名称和版本可重新取得验收包。

**3. 根据证据验收**

```yaml
action: review
unit: pier_pick
revision: 1
actor: fresh-review-task-id
context: fresh
receipt: 替换为提交结果返回的真实回执
passed: false
evidence: 第六秒车辆遮住了地标，无法与历史照片比较
```

使用 `feedback` 读取问题。返工时重发第 1 步的请求并添加顶层 `retry: 1`，下一次提交使用 `revision: 2`。若外部工具可能已计费，应先核实任务状态。系统不会自动重发请求。

**4. 复用已通过的结果**

```yaml
action: start
unit: repeated_shots
actor: montage-task-id
skill: reuse_check
inputs:
  assignments:
    - asset_id: {$from: pier_pick.asset_id}
      in_seconds: {$from: pier_pick.in_seconds}
      out_seconds: {$from: pier_pick.out_seconds}
```

其他依赖可用 `requires: [pier_pick]` 声明。已拒绝、内容发生变化或仍在等待验收的结果不可复用。用 `python -m lib.production status 项目ID` 检查当前步骤的任务版本和状态。已启动的任务全部通过后，原阶段验收和用户审批仍需完成。

**5. 单独执行工具**

```yaml
action: start
unit: audio_check
actor: editor-task-id
tool: audio_probe
operation: run
inputs:
  input_path: /absolute/path/to/approved/file.mp4
```

工具按项目授权执行一次，成功后直接生成验收包。若希望某个步骤只允许字幕烧录和编码，可在该步骤里添加以下配置。

```yaml
tools: [video_compose]
operations:
  video_compose: [burn_subtitles, encode]
```

## 实际边界

- 选择器显式限定为 rank 时仅按本地登记信息比较，不探测线上服务，不会生成素材。真实执行需另行授权和计费检查。
- 仅搜索时可使用 search 操作。下载候选前后要比对来源、身份和许可，避免搜索结果排序发生变化。
- 固定流程中的 craft 是可选技能清单。原有工具白名单、导演判断和人工审批继续生效。工具操作限制由动态计划的 operations 声明。
- 宿主负责真实的上下文隔离和模型费用登记。Python 可以校验角色 ID、验收证据和回执，无法单独证明两个模型会话确实隔离。
- 结构校验不会证明作品满足需求。提供商特有的结果字段、外部服务可用性和实际成片质量需要在真实项目中再验证。
- 兼容旧项目，只有使用 unit 派发的工作才建立逐项验收记录。未启用的项目继续使用原阶段检查点。
