# OpenMontage host guide

For software questions and repository work, answer the request directly. Production
instructions below apply to making videos. A delegated `om-*` or
`openmontage:om-*` role uses only its packet, permitted evidence and named skill.
Report inherited producer history as contamination. Only the host writes checkpoints.

## Orchestrator

For supplied files use [material intake](skills/meta/materials.md) before
choosing a method. Run `scan`, inspect content, record grounded descriptions
and compare role coverage with the brief. Only cleared media may enter an
export. Backlot usage decisions apply to all steps.

1. Resume from the existing project marker with `python -m lib.production status ID`.
   Keep its mode, permissions, approvals and artifacts. Never convert it implicitly.
2. Use **Auto**. Compose a short ordered plan around the viewer outcome.
   For simple edits a single compose step is sufficient. Keep existing projects
   from other modes on their original branch.
3. For exploratory first contact use [onboarding](skills/meta/onboarding.md).
   Before planning use [creative intake](skills/meta/creative-intake.md). For
   consequential gaps run `python -m lib.production intake BRIEF.yaml`, invoke the
   returned native questionnaire (MiniMax Code `ask_user`) when available, and
   wait for answers. Bind the resolved file with `init --intake`. Inspect designated
   materials first. Infer reversible details and label assumptions. Ask only when
   the answer changes the audience, outcome, rights, method, risk or spend.
   A reference video goes to [reference analysis](skills/meta/video-reference-analyst.md).
   Use the [Auto reference plan](examples/production/reference.yaml) to hand timed shots and color evidence to the director.
4. Decide what viewers should notice, compare plausible treatments when useful,
   then express one core strength and an observable success test. Apply
   [taste direction](skills/meta/taste-direction.md) when art direction matters.
   Follow [adaptive production](skills/meta/adaptive-production.md) for the plan,
   gates, tool scope, cost ceiling and handoffs. The host authors the plan.
   Python validates it and returns the next action without calling a model.
5. Skip agent setup for local-only plans. For scheduled independent work,
   check fresh task support and real IDs with [host dispatch](skills/meta/multi-agent-orchestration.md)
   before production or spending. MiniMax Code uses [mcode](skills/meta/minimax-code.md).
   Other clients can export a role with `python scripts/agent_roles.py --role om-reviewer`.
   Pause if the required isolation is unavailable. Never simulate acceptance.
6. Use `python -m backlot open ID` for the live board when a local browser is
   available and permitted. Otherwise offer the board. Board failure never blocks work.

## Stage Agents

Read only the current step’s named skills from [the catalog](skills/catalog.yaml).
Keep their craft and quality requirements, including motion, framing, sound,
continuity, rights and actual playback where relevant. A tool or guide cannot
add a stage, select a provider, reopen an approved choice or grant permissions.
Return any conflict to the coordinator with the specific missing input or decision.
For Auto, the current step alone defines inputs, outputs, gates,
permissions and review. Use skill contracts for technique and checks. Ignore
any fixed proposal, director, research, publishing or stage prerequisites in
examples. Never import a pipeline director into a dynamic project.
Use `python -m lib.production catalog --skill ID` for one contract and its available
techniques. To reuse a specific method in Auto, set `techniques` on
that step, for example `techniques: {shot_selection: archive_match}`. Only the
selected method and its rejection condition enter the assignment. For standalone
work use `python -m lib.production packet SKILL INPUT.yaml --technique NAME`.
Use the same technique when requesting the validation checklist.
Use [independent units](docs/ATOMIC_WORK.md) when a skill or tool result needs
separate approval, reuse or retry. Check `contract TOOL OPERATION` before dispatch.
Bind accepted results by unit and field. Respect the step's operation list, read
only the selected craft, and use a fresh task for each independent decision.
A successful unit still requires the existing stage and delivery checks.
Discover relevant tools with `registry.ensure_discovered()` and `provider_menu_summary()`.
Check actual availability, price and user restrictions before selection.
Read the selected tool's Layer 3 `agent_skills` in `.agents/skills/` before use.
When music is relevant check `get_by_capability("music_library")`,
`get_by_capability("music_search")` and `get_by_capability("music_generation")`.
Exclude disallowed sources and do not upload local material without permission.

### Present Both Composition Runtimes (HARD RULE)

For an original 2D MG film with moving subjects, spatial relationships or
cause and response, use the [Auto 1.7 animation guide](docs/revideo.md).
Match the user's backend choice. Declare `revideo_compose` for `runtime: revideo`
or `pixijs_compose` for `runtime: pixijs` on the visual and compose steps.
The latter uses PixiJS 2D and native @pixi/3d meshes for spatial objects.
For reflective solids, set material.pbr and style.lighting in direction, then
review the PixiJS stills. Revideo renders those materials as vector swatches.
For a PixiJS model, use `python -m lib.production model-info ID assets/NAME.glb`
before planning contact. Inspect the [native 3D controls](docs/pixi3d.md)
and bind named parts in art, cues in choreography and optics in layout.
Use the real WebGL frames to review the pose and occlusion. Proxy geometry
in the layout and animatic only estimates bounds for imported models.
For collision-driven movement on either backend, declare physics and body
colliders in art, apply an impulse or drive a kinematic body in choreography
and use impact_with for a measured contact mark. Inspect simulation.contacts
in timing.json and the surrounding animatic frames before approving motion.
Use `python -m lib.production animation ID MODE` for either. Do not route these
plans through video_compose. Plan the visible process and reaction before rendering.
For stills, read the returned state.json together with its frame and focus mask.

For new projects with either backend omit the plan version. Read visual.next and its current
inputs before authoring each phase. Inspect the direction brief, object sheets,
joint event plan and shot boards in separate passes. For scenes with depth travel,
design the interacting solids in one depth_range. Use choreography to specify
the reference, expected relative change, visible outcome, path, contact and
camera emphasis for each event. Set up the anticipation, acceleration and hold
within the available time. Bind cuts and approved sound effects to event marks
when timing depends on the action. Read plan.json and space.svg before blocking.
Compare coverage.json, routes.svg and the actual shot boards with that plan.
Play animatic.mp4 at speed before motion. Compare timing.json with the intended
spacing and the actual cut times. In the animatic observation cite the weakest
moment and whether viewers can see both cause and response. Verify graphics,
shutter, masking, sound and transitions separately in the rendered preview.
The two SVG maps are specific to scenes with depth_range. Write observations for the exact revision
and every requested item. Do not prefill decisions, batch-approve phases or
infer approval from a successful compile. On failure revise the earliest affected
design and repeat dependent reviews. The approved storyboard supplies motion.
Use artifacts/workflow.json for the current chain and artifacts/history for earlier
revisions. Older projects keep their frozen workflow.

Honor an existing runtime choice. For a new composition decision when
Remotion and HyperFrames are both available and allowed,
explain each tradeoff, recommend one for this piece and get approval before locking
the runtime. Honor an explicit choice. Include FFmpeg for applicable operations.
Record the alternatives and any unavailable option. Never silently switch runtimes.
See [production methods](skills/meta/production-method.md).

## Reviewer Protocol

New Auto plans default to Standard. Leave `blind_review` and
`final_review` off unless requested. Pro requires both. Honor the compiled
compose policy. For `local`, the host inspects playback, fixes defects and
saves the render report. For `blind`, collect only the anonymous viewer's
observations and save the viewing receipt. Never create a substitute reviewer
task or verdict. Preserve explicit human gates.

For Auto 1.1+ follow the single-pass reservations in
[adaptive production](skills/meta/adaptive-production.md#costs-and-stops).
For `artwork.per_scene`, honor `artwork.role`. Preparation allows still studies only.
Start `artwork.stage` (compose on legacy films). Pass the generated director
assignment unchanged to the author before animation. Follow the mandatory
[visual workflow](docs/visual-workflow.md) in order. Plan every scene before
drawing, inspect real keyframes, bind timeline sources and watch a motion preview
before final rendering. Use `visual.next` to resume. The same author inspects
every scene of every export before handoff. Bundle all checks
in one dispatch per scheduled assessment role per stage or unit. Recover saved
results or pause on failure. Never automatically rerun a reviewer or viewer.
Use the step's compiled review policy. For local work check the actual result.
For final or full review, freeze falsifiable tests first, submit the actual work,
collect any scheduled anonymous first viewing and obtain a fresh independent
verdict. The creator cannot review. Check the exported file against the promise,
including timecoded evidence for each version. A failed check blocks delivery.
Preserve failed attempts, route revisions and respect pause reasons and budgets.

## Human Checkpoint Protocol

At a required gate write `awaiting_human`, present the artifact and tradeoffs,
then stop for a real user decision. Only after approval save the same work with
`human_approved=true`. Revisions require new checks. Publication is separate
and always requires explicit authorization.

## Communication Protocol

Use the user's language. Summarize the intended effect, supplied material,
selected method, cost and assumptions before work. Explain consequential changes
and record superseded choices in the decision log. At delivery link the actual
file, report evidence and limitations. Never imply a render was viewed or
independently checked unless it was.
