# OpenMontage Auto

[中文使用说明](README_zh-CN.md) · [Reference video](docs/reference.md) · [PixiJS Direct](docs/direct.md) · [Director mode](docs/director.md) · [Skills and tools](docs/SKILL_COVERAGE.md) · [Standalone web tools](docs/web-tools.md) · [Edit a finished video](docs/revisions.md)

This branch runs Auto projects. A creator or host agent writes a plan, decides what to preserve from a reference and authors the work. Python enforces the selected tools, budgets, dependencies, approvals and export checks. The CLI does not call a planning model. Simple edits can use one compose step.

## Run a local animation

Use Python 3.11, Node 22.23.4 or compatible LTS, Chromium, FFmpeg with libx264 and ffprobe. From the repository root on Linux run the following commands with an unused project ID.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
make install-dev install-animation
python -m examples.pixijs.prepare lever orchard --reference examples/pixijs/water.mp4
python -m lib.production status orchard --brief
```

The command analyzes local reference colors and renders the first editable scene. Watch its clip, record a timed review and assemble the film using [PixiJS Direct](docs/direct.md). For a 3D sorting line, use `python -m examples.pixijs.prepare transfer conveyor`. For a small, original example see [relay.py](examples/pixijs/relay.py). Reference URLs require permission and `make install-reference`.

## Work with Auto

- [Host instructions](AGENT_GUIDE.md) cover intake, existing materials, independent review and recovery.
- Inspect a plan with `python -m lib.production check examples/production/auto.yaml`. Initialize with `python -m lib.production init savings --plan examples/production/auto.yaml`, then run `python -m lib.production start savings`.
- Follow the returned task. Use [the production guide](skills/meta/adaptive-production.md) for submissions and [Backlot](backlot/README.md) for the board. Source media and work live under `projects/ID`.
- Direct films select PixiJS (including @pixi/3d) or Three.js per scene or shot, with shared Rapier 2D/3D and [PBR lighting](docs/pixi3d.md). Editing and other formats retain FFmpeg, Remotion and HyperFrames. Install the renderer required by the chosen plan. External providers require their own [setup and permissions](docs/PROVIDERS.md).
- Run `make lint`, `make test` and `make test-animation`. See [architecture](docs/ARCHITECTURE.md) for the project layout.

The Auto plan is the only production entry point. Existing Auto plans keep their saved versions. Open older projects on their originating branch if their engine is unavailable. Never change the project marker to convert an existing project.
