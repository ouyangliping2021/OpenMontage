# OpenMontage Auto 独立版

这个分支只运行 Auto。简单裁剪可以只写一个合成步骤。制作 MG 动画时，可以从参考片出发，先设计事件的起因、过程和结果，再编排空间、角色、镜头和时间轴。创作者或宿主 Agent 负责编写计划、设计动作和审片，命令行负责执行工具、校验计划、保存进度和验证成片。

## 先做一条带参考片的动画

Linux 环境需要 Python 3.11、Node 22.23.4 或兼容的 LTS、Chromium、支持 libx264 的 FFmpeg 和 ffprobe。请在仓库根目录运行，项目名需要未被使用。

```bash
python3.11 -m venv .venv
source .venv/bin/activate
make install-dev install-animation
python -m examples.revideo.prepare lever orchard --reference examples/revideo/water.mp4
python -m lib.production status orchard --brief
```

用 `python -m examples.revideo.prepare impact studio --runtime pixijs` 创建黄铜球撞击骨牌的项目，查看[刚体碰撞和 PBR 布光](docs/revideo.md#刚体碰撞与-pbr)。

默认使用 Revideo。要用 PixiJS 和官方 `@pixi/3d` 制作三维分拣站，执行 `python -m examples.revideo.prepare transfer conveyor --runtime pixijs`。上面的参考片命令也可以加 `--runtime pixijs`，请使用新的项目名。两个后端共用[前期设计、审看和导出流程](docs/revideo.md)。

[示例成片](examples/revideo/lever-reference.mp4)从水循环视频提取主色，用于重新绘制果园远山和植被。小鸟移动后，横梁才转动，梨随之升起。命令会停在导演审看处。新 Revideo 项目依次审看导演方案、[对象原画](docs/revideo-preproduction/art.svg)和[分镜](docs/revideo-preproduction/storyboard.svg)，通过后才能渲染关键帧。按 [Revideo 制作指南](docs/revideo.md) 继续审看、生成动态预览和导出 MP4。省略 `--reference` 可使用原配色。

[海上捕获样片](examples/revideo/capture.mp4)展示自动生成的六个镜头。运行 `python -m examples.revideo.prepare capture offshore` 开始审看，查看[机位选择](docs/revideo.md#按动作选机位)。

要验证机械运动，可以看[回收舱无字幕样片](examples/revideo/descent.mp4)。运行 `python -m examples.revideo.prepare descent valley` 开始前期设计，审看通过后可生成七张关键帧。返回的 `motion_review` 列出分离、修正航向、制动和接地的速度变化。参见[运动规划与验收](docs/revideo.md#用事件规划运动)。

## 常用入口

- [参考视频生成](docs/reference.md)支持本地视频和获准访问的链接。安装 `make install-reference` 可增加链接读取、在线字幕和光流分析。默认禁止联网。
- [需求与执行](AGENT_GUIDE.md)涵盖素材、成本、评审和恢复。[独立技能与工具](docs/ATOMIC_WORK_zh-CN.md)介绍如何给步骤选择工具和技法。
- 用 `python -m lib.production check examples/production/auto.yaml` 检查计划。新建项目用 `python -m lib.production init savings --plan examples/production/auto.yaml`。运行 `python -m lib.production start savings` 获取当前任务。
- 用 `python -m backlot open savings` 查看项目。进度保存在 `projects/项目名`，用 `python -m lib.production status savings` 恢复。
- 运行 `make lint`、`make test` 和 `make test-animation` 验证环境。其他可选渲染器包括 Remotion、HyperFrames 和 FFmpeg。外部生成服务需要单独配置和授权。

本分支保留已有 Auto 项目的计划版本和审批记录。Direct 和固定流程的项目请在原分支继续制作，避免手动修改项目标记。
