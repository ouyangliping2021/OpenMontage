# Auto 参考视频生成

[参考分析技能](../skills/meta/video-reference-analyst.md)适用于“借鉴这条片子的节奏和镜头，为另一个主题制作新片”。若要剪辑原片，请按[素材流程](../skills/meta/materials.md)确认使用范围。获得分析权限不会自动获得发布、上传或复用原片的权利。

## 制作一条新片

[快速示例](../README_zh-CN.md)用 `--reference` 接受本地视频，将实测颜色按亮度分配到远山、中景和植被，保留主体轮廓和动作设计，生成可审看的 Revideo 关键帧。示例中的事件、几何造型和时长来自选定的研究场景。更换参考片会改变配色。要为新主题设计动作，请使用下面的 Auto 计划。

### 对照样片

| 参考片 | 原配色 | 应用参考色后的导出 |
| --- | --- | --- |
| [水循环](../examples/revideo/water.mp4) | [果园杠杆](../examples/revideo/lever.mp4) | [果园杠杆参考版](../examples/revideo/lever-reference.mp4) |

观察中景山坡和前景叶片的色彩变化。两版采用相同的动作设计，便于比较。

## 为自己的主题提取参考

复制并编辑[示例计划](../examples/production/reference.yaml)，设置观众、要传达的事实、时长、创意目标和验收标准。以下命令使用示例目标，项目名应未被使用。

```bash
python -m lib.production init study --plan examples/production/reference.yaml
python -m lib.production start study
python -m lib.production reference study examples/revideo/apple.mp4 --depth deep --save
python -m lib.production start study
```

第三步通过项目内的 `video_analyzer` 运行。每次分析独立保存到 `projects/study/artifacts/references/` 下。返回值中的 `file` 指向完整分析，包含分镜、关键帧、时间码、配色、可用的转写和分析缺口。检查 `steps_failed` 和 `has_transcript`。缺少光流依赖时动作类型可为 `unknown`。缺少字幕时不得推断原片台词。无有效画面时保留当前步骤。

- 本地分析只需要核心依赖和 FFmpeg。使用链接前执行 `make install-reference`，确认有访问与下载权限，并在**初始化之前**将计划的 `permissions.allow_network` 设为 `true`。用带引号的 URL 替换第三步的文件名。平台拒绝访问时请改用获准的本地副本。可选本地语音转写还需要 faster-whisper 和已准备好的模型。
- `--save` 用于仅产出 `video_analysis_brief` 的本地验收步骤。有人工审批时会停在 `awaiting_human`。Pro 或关键步骤请省略该参数，通过[独立评审](../skills/meta/adaptive-production.md)提交真实证据。
- 使用 `video_analysis_brief` 的步骤会收到摘要和对应的检查点。导演任务写入 `artifacts/director.json`，摘要最多展示前 20 个镜头。逐个观察关键帧，补充主体、主体动作、环境、空间构图和镜头五方面的判断，写明哪些要保留、哪些要改变。
- 例如，保留“蓄力、释放、反应”的节奏，把落果的接触改成小鸟走远引发横梁转动。用新主题的对象和动作填写 [Revideo 和 PixiJS 共用的阶段输入](revideo.md)。对比实际画面、节奏与因果关系后再导出。增加镜头、调整取景、设计新事件仍需作者或宿主 Agent 做选择。
