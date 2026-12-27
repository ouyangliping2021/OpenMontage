# PixiJS Direct

新建 MG 项目使用 Auto 2.0、PixiJS 8 和官方 `@pixi/3d`。宿主 Agent 写剧本、设计场景、观察实际动作，命令行负责保存、编译、检查、混音和合成。本地制作不需要模型 API 密钥。需要 Python 3.11、Node LTS、Chromium、FFmpeg 与 ffprobe。先执行 `make install-dev install-animation`，然后在仓库根目录激活虚拟环境。

## 1. 全片规划

先读[三秒计划](../examples/production/relay.yaml)。新项目一次保存需求与分场表。写清全片视觉方向、每场时长、动作、镜头意图和旁白。静音片可留空旁白。每场时长乘帧率应为整数。

```bash
python -m lib.production direct wheel plan examples/production/relay.yaml
```

有参考片时先用[参考分析](reference.md)完成输入步骤。在已有的 PixiJS 项目中，提交不含 `production` 的分场表。参考片的色板、节奏和镜头数据见 `python -m lib.production status ID` 的 `reference`。把选择借鉴的内容写进全片方向和具体设计。需要本地参考片演示时，以下命令会提取配色、重绘远景并渲染一场。

```bash
python -m examples.pixijs.prepare lever orchard --reference examples/pixijs/water.mp4
```

全片计划保存在 `artifacts/film.json`。可用 `audio: assets/audio/mix.wav` 绑定已获准使用的音轨。已有语音或剧本步骤仍可在 compose 前执行。旁白文本不会自动合成语音。若需旁白，在计划中指定 `require_audio: true` 并提供音轨。场内的 `sections` 可用 `id`、`start_seconds`、`end_seconds` 标记实测的本地时间，供事件中的 `narration` 引用。

## 2. 单场设计

[SceneBuilder 示例](../examples/pixijs/relay.py)一次描述舞台、材质、布局、节拍和动作因果。用 `add` 放置物体，`beat` 返回节拍编号，`action` 关联动作与触发事件。给 `shots` 添加手动机位或留空自动调度。详情按需查看[动作和材质](animation-controls.md)以及[原生三维参数](pixi3d.md)。只提交数据，项目内代码不会被渲染器执行。

```bash
python -m examples.pixijs.relay | python -m lib.production direct wheel design -
```

每场以 0 秒为起点。跨场使用硬切，需要相机连续跟随、共享物理状态、图形转场时将相邻镜头放在同一场中。多场可独立编写并依次提交。保存后每场的 `artifacts/scenes/场景ID/design.json` 可直接编辑。

## 3. 自动编译与渲染

提交设计即渲染。先保存设计，再验证结构、求解动作与机位、生成实际片段。输出包括可播放的 `movie.mp4`、解码抽帧图 `sheet.png`、镜头与事件时间 `timing.json` 和动作检测报告 `render.json`。失败时查当前场的 `error.json`。修正已保存的文件后执行以下命令。

```bash
python -m lib.production direct wheel render --scene relay
python -m lib.production direct wheel status
```

不带 `--scene` 的 render 复用有效片段。相机或材质调整只影响对应设计。每次恢复先读 status，按返回的 scene 和 next 继续。重复的编译错误应修复输入，避免重读全库。状态显示已完成时，常规 `python -m lib.production status wheel --brief` 会返回交付记录。

## 4. 审看与返工

观看当前场的片段，核对主体运动、接触、遮挡和视线引导。对照抽帧图及 warnings，选最值得检查的一个场内时刻。在 review.yaml 填写实际观察。revision 来自上一步的结果，使用完整值。以下为待填表单。

```yaml
id: relay
revision: "<当前片段的 revision>"
at: 1.25
accepted: false
observation: "<该时刻看到的动作与需要修改的地方>"
```

```bash
python -m lib.production direct wheel review review.yaml
```

不合格时改动这一场，重新渲染和观看。确认已符合意图后填写 `accepted: true` 和观察结果。不能沿用其他版本的审看结论。程序校验解码帧、采样和依赖，画面质量由观看者判断。

## 5. 合成与交付

```bash
python -m lib.production direct wheel finish
python -m lib.production status wheel --brief
```

程序按分场表顺序复用已审视频流，叠加全片音轨与场内事件音效，检查时间戳、帧数、尺寸和音轨。默认交付 `renders/final.mp4` 和 `artifacts/delivery.json`。可在计划中选择 `profile: prores422` 或 `prores4444` 输出 MOV，`supersample` 支持 1、2、3。最终检查画面衔接和音画同步。显式要求人工批准、盲审、独立评审时沿用项目的交付条件，finish 不会替人批准。保留项目根目录的 execution.sqlite3 及输入资产以便复核。已完成的项目请使用新项目名创作其他版本。
