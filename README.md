# OpenMontage Auto

[中文使用说明](README_zh-CN.md) · [Reference video](docs/reference.md) · [Revideo and PixiJS](docs/revideo.md) · [Skills and tools](docs/SKILL_COVERAGE.md)

This branch runs Auto projects. A creator or host agent writes a plan, decides what to preserve from a reference and authors the work. Python enforces the selected tools, budgets, dependencies, approvals and export checks. The CLI does not call a planning model. Simple edits can use one compose step.

## Run a local animation

Use Python 3.11, Node 22.23.4 or compatible LTS, Chromium, FFmpeg with libx264 and ffprobe. From the repository root on Linux run the following commands with an unused project ID.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
make install-dev install-animation
python -m examples.revideo.prepare lever orchard --reference examples/revideo/water.mp4
python -m lib.production status orchard --brief
```

The example defaults to Revideo. For a 3D scene, run `python -m examples.revideo.prepare transfer conveyor --runtime pixijs`. Use `--runtime pixijs` with the reference example as well. The two backends use the same review stages and export commands.

The lever example starts an animation with colors measured from the water cycle study. Follow the [animation guide](docs/revideo.md) to review direction, [object art](docs/revideo-preproduction/art.svg) and [storyboards](docs/revideo-preproduction/storyboard.svg) before rendering keyframes. For an authorized URL or optical flow, add `make install-reference` and follow [reference intake](docs/reference.md). Local analysis and rendering need no provider key.

Watch [offshore capture](examples/revideo/capture.mp4) for a six-shot sequence with automatic low, high and level views. Run `python -m examples.revideo.prepare capture offshore` to begin the staged review.

For a mechanics example, watch the [survey pod](examples/revideo/descent.mp4) or run `python -m examples.revideo.prepare descent valley`. Its motion report shows inherited release velocity, steering, braking and touchdown.

## Work with Auto

- [Host instructions](AGENT_GUIDE.md) cover intake, existing materials, independent review and recovery.
- Inspect a plan with `python -m lib.production check examples/production/auto.yaml`. Initialize with `python -m lib.production init savings --plan examples/production/auto.yaml`, then run `python -m lib.production start savings`.
- Follow the returned task. Use [the production guide](skills/meta/adaptive-production.md) for submissions and [Backlot](backlot/README.md) for the board. Source media and work live under `projects/ID`.
- Auto supports Revideo, PixiJS with @pixi/3d, FFmpeg, Remotion and HyperFrames. Both animation backends replay Rapier 2D/3D rigid bodies. PixiJS supports [PBR materials and lighting](docs/revideo.md#刚体碰撞与-pbr). Install the renderer required by the chosen plan. External providers require their own [setup and permissions](docs/PROVIDERS.md).
- Run `make lint`, `make test` and `make test-animation`. See [architecture](docs/ARCHITECTURE.md) for the project layout.

The Auto plan is the only production entry point. Existing Auto plans keep their saved versions. Use the original branch for Direct or fixed workflow projects. Never change the project marker to convert an existing project.
