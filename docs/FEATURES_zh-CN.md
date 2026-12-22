# OpenMontage 功能清单

适用于 `refactor/adaptive-production` 分支，包含 MiniMax Code 本地插件 1.2.0。

用户可以直接用自然语言描述想做的视频，指定一个混合素材目录，并说明限制。客户端 Agent 负责理解需求、选择方法和执行制作。OpenMontage 提供技能、工具、权限检查、进度保存、验收记录和 Backlot 看板。

## 快速体验

在已配置好的客户端里打开仓库，直接输入以下需求。

> 用 materials 目录里的产品手册和实拍照片，给第一次使用的客户做一条 30 秒操作说明。重点是让人看清模式切换按钮。只用本地资料，用代码做放大和箭头标注。不得联网、付费或生成图片和视频。先告诉我缺什么，有歧义时用问卷确认。

预期流程是扫描目录、核实手册中的步骤、确认照片用途、制定最短可行计划、制作动画、核验导出文件并独立审片。资料足够时可跳过联网调研、传统提案和素材生成。

## 1. 制作模式

| 模式 | 适用场景 | 工作方式 |
| --- | --- | --- |
| Auto | 大部分新项目，默认模式 | 根据观众、目标、素材和限制组合步骤。可省略不需要的阶段 |
| Direct | 已明确的裁剪、转码、单次制作或现有成片验收 | 仅保留一个 compose 交付步骤，可直接检查已有文件 |
| Pipeline | 指定固定工作流或恢复已有项目 | 使用原有 12 条生产流水线的清单、阶段顺序和审批点 |

固定流水线包括动画解说、动画、数字人、角色动画、电影风格、片段工厂、纪录片蒙太奇、混合制作、本地化配音、播客改编、屏幕演示、口播。已有项目按保存的模式恢复。

## 2. 技能与工具

| 能力 | 当前支持 |
| --- | --- |
| 全量技能清点 | 169 份指南，覆盖 12 条固定流水线的 88 个阶段 |
| 可复用技能 | 33 个通用能力、22 个制作方法，共 55 个可直接选择的技能 ID |
| 专用指南 | 12 份执行制片人指南、88 份阶段导演指南、3 份历史示例。另有 11 份协作与维护协议 |
| 技能约定 | 每个可复用技能声明适用任务、输入、产出和验收检查，按需关联工具和权限 |
| 制作方法 | 纯代码、代码结合已有素材、已有素材剪辑、授权素材库、生成式制作、混合制作、自动选择 |
| 运行时 | Remotion、HyperFrames、FFmpeg，受本机安装情况和网络权限限制 |
| 权限控制 | 动态计划默认关闭网络、搜索、素材库和图像、视频、音频生成，付费额度为零 |
| 降低上下文开销 | 按步骤取用技能和输入、缓存提取结果、限制摘录长度、保留未受影响的工作 |

### 专业制作与流程边界

Auto 和 Direct 只按当前任务选择技能，不能把固定流程的导演指南加入步骤。两种模式都保留专业检查。比如处理参考视频时，分析主体、主体运动、场景、空间构图和摄影机，区分实际观察与制作方式推断。是否联网、出提案、制作样片、生成素材，由当前任务和用户授权决定。

| 场景 | 当前行为 | 必须保留的检查 |
| --- | --- | --- |
| 精确剪辑、转码 | FFmpeg 剪辑可用本地文件路径。转码、烧录字幕、叠加图层无需新建提案 | 切点、时长、音画同步、成片回看 |
| 代码动画或 3D 场景 | 沿用已批准的制作方式和渲染引擎，缺少运行条件时报告阻塞 | 镜头运动、空间连续性、材质和实际帧效果 |
| 产品演示 | 依据已批准的产品信息和素材设计镜头 | 型号、包装、操作顺序和文字可读性 |
| 参考视频 | 可只返回分析结果，观察到运动不代表使用了 AI 生成 | 时间码、五维镜头分析、创意差异、素材权限 |
| 口播字幕 | 需要逐字高亮、特殊样式或叠加图表时，Remotion 不可用会阻止降级 | 字幕时序、遮挡、图表和文字层完整性 |

`video_compose.render` 可从冻结计划继承运行时。剪辑引用素材 ID 时提供素材清单，模板渲染需要指定视觉类别。已批准的视觉类别和交付承诺仍要遵守。输出文件成功不代表独立验收通过。

`python -m lib.skill_audit` 校验技能分类、映射和工具引用，同时扫描通用技能、注册工具说明及工具直接关联的底层指南，发现常见的强制切换流程指令。文字规则不能识别所有语义冲突。实际画面质量、第三方可用性和 Token 节省幅度仍需按项目评估。

### 55 个可复用技能 ID

下表按创作任务分组，方便从单份清单查找。技能告诉 Agent 如何做，工具负责具体执行。开发环境本次发现了 164 个已注册工具，实际可用数量取决于本机依赖、账户和授权。

| 想完成的任务 | 技能 ID |
| --- | --- |
| 理解需求、盘点资料、核实事实、分析参考视频 | `intake` · `materials` · `research` · `reference` |
| 创作策略、审美方向、故事脚本、场景方法 | `strategy` · `taste` · `script` · `scenes` |
| 短片、长片、产品广告、出镜讲解、屏幕录制 | `short_form` · `long_form` · `product` · `presenter` · `capture` |
| 镜头设计、补充镜头、素材库、理解视频、识别切点 | `cinematography` · `broll` · `stock` · `understand` · `scene_detect` |
| 图表、示意图、数学动画、三维场景、字体排版 | `data` · `diagram` · `math` · `world` · `type` |
| 代码创作、动画方式、动效、手绘、水墨风格 | `code` · `animation` · `motion` · `drawing` · `ink` |
| 生成图片、选择图像服务、生成视频 | `images` · `image_provider` · `video` |
| 按不同模型编写视频提示词 | `grok_prompt` · `hunyuan_prompt` · `ltx_prompt` · `seedance_prompt` · `sora_prompt` · `veo_prompt` |
| 画质处理、抠图、人像修复、放大、调色 | `enhancement` · `cutout` · `face_restore` · `upscale` · `grade` |
| 声音设计、配音指导、转录、音乐、口型同步、字幕 | `audio` · `voice` · `speech` · `music` · `lip_sync` · `subtitles` |
| 剪辑、拼接、合成、渲染和验收 | `edit` · `stitch` · `compose` · `ffmpeg` · `remotion` · `hyperframes` · `review` |

## 3. 需求理解与原生问卷

- 已知信息优先。明确的剪辑任务可以跳过提问，低影响假设写入计划。
- 仅询问会改变成片或使用权限的未知项，可涉及目标、受众、制作方式、资料来源、素材权利和预算。
- MiniMax Code 使用 `ask_user`，Claude Code 使用 `AskUserQuestion`，Codex 按会话能力使用 `request_user_input` 或 `request_user_input_async`。没有对应工具时在对话中询问。
- 由主会话识别问题、调用真实工具、等待回答并写入需求文件。Python 命令生成参数，单独运行时不会弹窗。
- 绑定需求文件后，未回答的必选项、冲突的受众、方法、来源和费用限制会阻止动态计划初始化。默认选项和超时都不能代替用户授权。

## 4. 混合素材目录

无需按类型预先分文件夹。可提供一个或多个文件和目录。原件留在原位，系统扫描子目录并跳过目录内的隐藏文件和符号链接。

| 输入 | 自动处理 | 仍需注意 |
| --- | --- | --- |
| TXT、Markdown、CSV | 按行提取并定位 | 使用 UTF-8 编码 |
| PDF、DOCX、XLSX | 提取可读文本，保留页码、段落、表格或工作表行号 | 扫描件需另做 OCR，受保护文件需先解密 |
| 图片 | 缩略图、尺寸、色彩、亮度、对比度及质量提示 | 主体、按钮位置和品牌一致性需要查看原图 |
| 视频 | 流信息、时长、代表帧拼图、候选镜头变化 | 镜头变化默认检查前 180 秒，精确剪点需回看 |
| 音频 | 音频流信息、波形、峰值和响度抽样 | 波形分析取前 60 秒。语音转录需本地模型 |
| 重复文件 | 按 SHA-256 合并，保留副本路径，共享用途决定 | 内容变化后按新版本重新判断 |
| 损坏或不支持的文件 | 逐个标记为不可用并继续处理其他文件 | 修复后可刷新。当前不解析 PPTX |

系统依据文件名、文档内容、转录和观察记录提出用途建议。客户端应检查有疑问的画面和声音，把主体、可用片段、时间码和不确定性写回索引。不能从文件名推定版权或用户授权。

### 素材角色

| 角色 | 标识 | 用途 |
| --- | --- | --- |
| 事实依据 | `evidence` | 支撑可追溯的事实引用 |
| 原始画面 | `footage` | 用户确认后可用于剪辑 |
| 视觉参考 | `reference` | 仅分析风格，不直接入片 |
| 品牌资产 | `brand` | 确认后的标志、品牌图像或视频 |
| 音频素材 | `audio` | 确认后的配音、音乐或视频音轨 |
| 待确认 | `pending` | 需要进一步判断用途 |
| 排除使用 | `excluded` | 不作为生产输入 |
| 不可用 | `invalid` | 损坏、缺少可提取内容或格式不支持 |

动态计划可用 `material_needs` 声明必需角色。系统通过 `review_materials` 提示补齐缺口，在提交成片时校验。实际内容是否足以讲清主题仍由 Agent 对照画面和证据判断。

## 5. Backlot 素材管理

运行 `python -m backlot open 项目ID`，在项目看板展开 **Project materials**。

- 查看去重数量、待检查项目、已确认项目、不可用文件及缺失角色。
- 按文件名、标签、用途或未确认状态筛选，分批加载。
- 查看图片缩略图、视频代表帧、音频波形、摘录数量、分析标签和风险提示。
- 选择用途后点击 **Confirm** 确认，点击 **Revoke** 撤销。用户决定优先于自动建议。
- 旧页面提交过期决定时会被拒绝。使用最新看板重新检查，避免覆盖他人刚保存的修改。
- 素材变更会使受影响的步骤重新开放，历史检查点保留。确认素材不会自动批准制作阶段、付费、上传或发布。

## 6. 调研、验收与返工

支持跳过调研、仅本地资料、按缺口补充、深入调研。联网搜索需要明确权限和可用工具。

| Auto 和 Direct 等级 | 合成前的普通步骤 | 合成前的关键步骤 | 观众盲审 | 最终独立评审 |
| --- | --- | --- | --- | --- |
| Standard（默认） | 主会话检查 | 独立定标、执行和验收 | 默认关闭 | 默认关闭 |
| Pro | 独立定标、执行和验收 | 同左 | 强制开启 | 强制开启 |

在计划顶层填写 `level: standard` 或 `level: pro`。Standard 可分别用 `blind_review: true` 和 `final_review: true` 开启对应环节。只开盲审时，观众提供匿名观看记录，主会话判断是否可以交付。Pro 显式关闭任一项会导致校验失败。两项均关闭时按[本地交付示例](auto-visual-review.zh-CN.md)执行。已有冻结计划继续按原配置恢复。

- 每个项目有核心优势和可观察的成功条件。独立验收需要新的任务上下文和真实任务 ID。
- 成片检查实际文件、时长、分辨率、可选音轨要求、文件哈希。原创画面还需保存实帧自查记录。
- 默认每步最多返工两次，同一方向最多退回一次，全项目最多退回三次。同一标准连续失败会要求仲裁或用户决定。
- 支持调用次数、时间、Token 和金额限制。达到限制后暂停并保留结果。客户端须上报外部用量并遵守授权范围，无法自动统计客户端全部内部消耗。
- 支持检查点恢复、人工审批、上游退回、保留无关步骤及历史记录。发布必须单独授权。

## 7. 可复制的命令

以下例子在仓库根目录、已激活 Python 环境的终端中执行。普通用户也可让客户端代为操作。

### 检查技能、问卷和制作计划

```bash
python -m lib.skill_audit
python -m lib.production catalog
python -m lib.production catalog --skill code
python -m lib.production intake examples/production/intake.yaml
python -m lib.production check examples/production/auto.yaml
```

### 把问卷答案绑定到项目

参考 `examples/production/intake.yaml`。由客户端把已知信息写入 `known`，把实际答复按字段 ID 写入 `answers`，直到命令返回 `ready`。以下命令使用你自己的需求文件和与其匹配的制作计划。

```bash
python -m lib.production intake brief.yaml
python -m lib.production init my-film --plan plan.yaml --intake brief.yaml
```

### 扫描一个混合目录并启动本地项目

先把文件放到仓库下的 `materials/`，或将本地计划中的路径改为实际目录。下面的 `demo` 是示例项目 ID。

```bash
python -m lib.production scan demo materials
python -m lib.production init demo --plan examples/production/local.yaml
python -m lib.production materials demo --limit 10
python -m lib.production status demo
python -m backlot open demo
```

### 检查、转录或更新单份素材

用上一步返回的实际文件 ID 替换 `SHA`。转录命令需要可选依赖 `faster-whisper` 和已安装的本地模型目录，不会自动下载模型。可用 `python -m pip install faster-whisper` 安装依赖，模型目录应包含 `model.bin` 和 `tokenizer.json`。

```bash
python -m lib.production inspect demo SHA
python -m lib.production excerpt demo SHA --query 按钮
python -m lib.production describe demo SHA "已核对正面实拍图，右侧有模式按钮" --role footage
python -m lib.production transcribe demo SHA --model /path/to/local-model
python -m lib.production materials demo --refresh
```

### MiniMax Code

```bash
python scripts/agent_roles.py --check
python scripts/agent_roles.py --install-minimax
mcode plugin list -m local --json
```

本地插件提供 5 个角色和 1 个制作技能。若已有旧版或自行修改的插件，请先将旧目录备份到插件目录外，安装器不会覆盖已有修改。启动新会话后确认实际可用的角色、权限和问卷工具。

## 8. 使用边界

- Agent 在客户端中运行。命令行检查和初始化不会独立生成整条视频，也不会代替观众进行审美判断。
- 本地检查主要使用文件内容、技术指标和规则。语义判断、复杂转录、联网核实和独立审片依赖相应工具、模型或客户端能力。
- 注册工具可以检查项目权限和已索引路径。任意脚本、外部命令、非登记工具和客户端自身仍需由宿主执行相同限制。
- 工作目录中的索引、摘录和转录可能含敏感内容。请妥善保管项目目录，勿将其作为公开素材库发布。

更多细节见仓库的 `README_zh-CN.md`、`docs/SKILL_COVERAGE.md`、`skills/meta/creative-intake.md` 和 `skills/meta/materials.md`。
