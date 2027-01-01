# OpenMontage Auto 独立版

这个分支只运行 Auto。简单裁剪可以只写一个合成步骤。制作 MG 动画时，可以从参考片出发，先设计事件的起因、过程和结果，再编排空间、角色、镜头和时间轴。创作者或宿主 Agent 负责编写计划、设计动作和审片，命令行负责执行工具、校验计划、保存进度和验证成片。

## 先做一条带参考片的动画

Linux 环境需要 Python 3.11、Node 22.23.4 或兼容的 LTS、Chromium、支持 libx264 的 FFmpeg 和 ffprobe。请在仓库根目录运行，项目名需要未被使用。

```bash
python3.11 -m venv .venv
source .venv/bin/activate
make install-dev install-animation
python -m examples.pixijs.prepare lever orchard --reference examples/pixijs/water.mp4
python -m lib.production status orchard --brief
```

命令会提取参考片配色，在 `projects/orchard/artifacts/scenes/lever/` 保存设计、片段、动作报告和抽帧图。播放 `movie.mp4`，按照 [PixiJS Direct 五步流程](docs/direct.md)记录观察并合成。用 `python -m examples.pixijs.prepare transfer conveyor` 验证三维传送带，或用 `python -m examples.pixijs.prepare impact studio` 查看刚体碰撞。编写原创场景可从[简短 Python 示例](examples/pixijs/relay.py)开始。

## 常用入口

- [成片局部修改](docs/revisions.md)支持修改一场、指定帧或局部矩形。先用 `python -m lib.production revise ID status` 确认范围，预览后可采用或撤销。
- [Agent 独立网页工具](docs/web-tools.md)提供 `web_search`、`web_fetch` 和无头 `browser_use`。仅显式调用，互不触发。
- [参考视频生成](docs/reference.md)支持本地视频和获准访问的链接。安装 `make install-reference` 可增加链接读取、在线字幕和光流分析。默认禁止联网。
- [需求与执行](AGENT_GUIDE.md)涵盖素材、成本、评审和恢复。[独立技能与工具](docs/ATOMIC_WORK_zh-CN.md)介绍如何给步骤选择工具和技法。
- 用 `python -m lib.production check examples/production/auto.yaml` 检查计划。新建项目用 `python -m lib.production init savings --plan examples/production/auto.yaml`。运行 `python -m lib.production start savings` 获取当前任务。
- 用 `python -m backlot open savings` 查看项目。进度保存在 `projects/项目名`，用 `python -m lib.production status savings` 恢复。
- 运行 `make lint`、`make test` 和 `make test-animation` 验证环境。其他可选渲染器包括 Remotion、HyperFrames 和 FFmpeg。外部生成服务需要单独配置和授权。

需要先看全片分镜和动态预演、再按场景渲染与返修时，使用[导演模式](docs/director.md)。Backlot 可以播放预演、查看镜头和遮挡证据，并按时间码留意见。

本分支保留已有 Auto 项目的计划版本和审批记录。[Direct](docs/direct.md) 支持逐场或逐镜头选择 PixiJS、PixiJS 3D 和 Three.js。用 `python -m examples.pixijs.prepare transfer conveyor3d --renderer threejs` 试渲染。使用已移除引擎的项目请在原分支继续制作。
