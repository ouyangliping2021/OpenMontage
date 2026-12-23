# Adaptive production

Use this contract for Auto and Direct. When delegated an individual step,
stay inside the assignment. The host alone handles planning and checkpoints.

## Delivery settings

New Auto and Direct plans default to `level: standard`. Both top-level
booleans `blind_review` and `final_review` default to false in Standard. Turn
on either or both when requested. For `level: pro` omit the switches or set
both true. Disabling either fails validation. Never silently change levels.
Frozen plans keep their original settings.

Always check playback against the brief and resolve renderer errors. For
`review_policy: local_delivery` skip StageReview and all delegated delivery
roles. Save only `render_report` in artifacts. Omit the checkpoint `review`.
Use `python -m lib.production probe PATH` for output fields. Save verifies
the actual files, plan and material choices. Honor human gates. Correct defects
locally. Do not create substitute review units or claim independent acceptance.

## Making the picture

Read the compiled `artwork` instruction. An authored Auto step receives creative
guides in the same assignment, with its existing permissions, output names and
runtime. Never schedule an agent for each guide.

**If artwork.per_scene is true**, read [the visual workflow](../../docs/visual-workflow.md).
Use the approved scene_plan if assigned. Start the director stage in artwork.stage.
Forward the generated director task unchanged. Save each phase immediately.
For preparation produce only still studies. For the director submit scenes →
direction → sets → layout → staging → motion → keyframes → inspect → sources →
preview → ready. Export uses the accepted sources unchanged. Projects frozen at
1.4 retain the compose-only sequence without sources. Use `visual ID proof VIDEO` after final rendering.
Keep a study for every scene, nested as `studies[output_path][scene_id]`.
Use the storage rules in step 4 below. Never substitute a single board for a film.

**For assignments with artwork and no per_scene flag** use the following board workflow.

1. Choose a physical demonstration of the inference. Work through scene design,
   illustration, spatial layout and staging in order. For existing footage use
   the real setting and silhouettes, inventing only the authorized overlays.
   Write a compact board like [this lever study](../../examples/production/staging.yaml).
   Use [the drawing](../../examples/visual-direction/lever.html) to study contact
   and focus. Invent the actual subject and artwork for the brief.
2. Run `python -m lib.production block ID board.yaml` before implementing.
   Inspect the boxes. Revise the layout until cause, contact and payoff have
   space. For multi-step work carry the board through a declared output and
   compose input. Keep output-specific boards for different crops or timings.
3. Use the selected runtime. Make a rough motion test, then inspect the actual
   export using the render study guide. Run
   `python -m lib.production proof ID renders/cut.mp4 board.yaml` for each
   version. Video paths are project relative. Inspect the sheet, decoded frames
   and playback. Correct defects locally before saving.
4. Where `proof_per_export` is true, key studies by the exact output path.
   For local delivery save them in `artifacts.render_report.metadata.artwork`.
   For blind, final or full use `run.submit(director, artifacts, artwork=studies)`.
   Each individual study follows this example.

```yaml
proof: <proof ID returned for this export>
observations: [Pear is low, Feet clear the marks, Same pear rises above the pin]
weakest: 1
decision: The beak now reads against empty sky.
previous: <previous proof ID if corrected>
correction: Lowered the distant ridge behind the moving beak.
```

Use a zero-based weakest index. Keep the corrected instant in both studies.
Omit both optional repair fields when the first version holds. Provide an honest
reason for keeping it. A missing or stale frame proof blocks submission.
Reuse the same study for the checkpoint and any human approval.

## Direct the image before scaling up

For original visual storytelling, specify `visual_direction` with three concrete
strings, `art` (subject, light, material), `camera` (what changes across a shot or
cut), and `graphics` (what deserves screen space). See the Auto example. For
visually ambitious work select taste, cinematography, type and feasibility_test
where useful. Compare a sparse and a dense frame plus a moving test of the hardest
action before batch rendering. Record the weakest choice, change it and inspect
the result. Send the decisions to compose through declared inputs.

Without independent final review, the author receives the plan's
`visual_direction` directly. For independent review use any scheduled
`visual_tests` as described in [independent reviewer](independent-reviewer.md).
A simple trim does not need a new design or an extra stage.

## Choose the smallest sufficient plan

For user materials apply [material intake](materials.md) before planning, including
a local scan and subject review. Resolve important unknowns through
[creative intake](creative-intake.md). Bind answers using `init --intake`.
Check the selected step’s `skill_contracts`. For each ID rely on technique
and verification, and ignore stage order or fixed artifact examples in its guide.
Apply that scope to tool and provider guides as well. Match the checks to the
work. For a cut, inspect boundary frames, audio sync and duration. For motion,
inspect timing and continuity in playback. For evidence, trace decisive claims
to the source. For a reference, separate observable techniques from guesses
about how it was made. A technical probe alone cannot verify creative intent.

Use the project goal, existing assets, audience and constraints. Do not add
research, a proposal, script, shot list, generation or a separate edit unless
it resolves a specific risk or produces a needed input. Combine related work.
Every plan ends in `compose`. For directed Auto films, finish script, timing,
style studies and other prerequisites before the single animation step.
The animation step may be compose itself. Never commission a complete timeline
as preparation. Only an explicitly inspected full-quality master can be reused.
Do not add a release step. Keep the named pipeline guides for fixed mode.

1. Pick [methods](production-method.md) by beat. Inspect [local inputs](materials.md)
   and choose a [research policy](adaptive-research.md). Default to no searches
   when evidence is sufficient. Use critical review for consequential facts.
2. Start from the nearest [example](../../examples/production/). Write YAML
   with the exact request, viewer intent, audience, constraints, assumptions,
   core strength and success test. Declare material paths, runtime, output
   targets, level and limits. Declare each step's goal, short skill IDs, tools,
   inputs from earlier outputs and unique outputs. A step's tools list is
   an allowlist. `research` produces `evidence_notes`. Leave compose outputs
   implicit. Compose produces `render_report` and adds the `final_review`
   artifact only for independent final review. Use existing artifact schemas.
3. Set `gate: true` for decisions the user needs to approve. Set `critical: true`
   to separate design, execution and verification on a particular step.
   Do not infer permission for uploads, generation, paid work or publishing.
   Set an explicit cost ceiling for authorized spending. Confirm high-impact
   choices and inferred constraints before freezing the plan.
4. Check with `python -m lib.production check PLAN.yaml`. For more detail use
   `catalog` or `schema`. Initialize with `python -m lib.production init ID --plan PLAN.yaml`.
   The project stores a frozen copy. Use a new ID for a materially changed brief.
   Never edit a frozen contract in place.

## Execute and resume

`python -m lib.production start ID` starts the current step and prints its scope.
`status ID` reports the next action. Read only declared inputs. Use short
summaries, locators and versioned media paths. Resume the latest saved round
before creating a new one. Never resend entire chat history, logs or inventories.

| Compiled policy | Who works | Who checks |
| --- | --- | --- |
| local | Host | Host verifies outputs. No independent claim. |
| blind | Host freezes tests and makes the export | Fresh viewer only. Host checks the observations. |
| final | Host freezes tests and makes the export | Fresh reviewer, plus a viewer when scheduled |
| full | Fresh criteria designer and fresh director | Fresh reviewer, plus a viewer when scheduled |

Pro steps, critical work before compose and deep research use full separation.
At compose, the switches determine which assessments run. Marking compose
critical never enables a disabled assessment.

For blind, final and full use [host dispatch](multi-agent-orchestration.md).
Call `run.criteria_packet()` without a brief. For blind and final use
`designer=None` and `director=None`. For full use distinct tasks. Dispatch a
viewer only if `run.blind`. In blind-only mode compare the observations to the
brief and save the receipt from `record_blind` as `review` if ready. Recover it
with `run.blind_receipt()` on resume. Do not request a reviewer verdict. If the
observations reveal a defect, retain the evidence and pause for direction.
For final and full, the reviewer inspects the actual file and cites the frozen
`target.core_strength` and `target.success_test` verbatim.

Write a checkpoint using `write_checkpoint` or `python -m lib.production save ID FILE.yaml`.
The file has `stage`, `status`, `artifacts`, the sealed `review` if applicable
and `human_approved` only after approval. For example, a local step can save
`{"stage":"balances","status":"completed","artifacts":{"monthly_totals":[480,600]}}`.
Check `status` after a failure. Preserve approval evidence. A return to an
earlier step invalidates that step and consumers of its outputs.

## Reuse and revision

For work that should survive unrelated edits, use [independent units](../../docs/ATOMIC_WORK.md).
Declare the minimum `operations` per listed tool. Reuse accepted outputs through
`$from` and name other prerequisites in `requires`. Review actual media with a fresh
task before accepting a unit. Correct stale or rejected results within the existing
limits. Respect the compiled stage policy and any human gate.

## Costs and stops

Use `python -m lib.production tool ID NAME INPUT.json` or
`lib.production.execute_tool(project, name, inputs)` for registered tools.
Bind direct calls with `project_scope(project)` or `OPENMONTAGE_PROJECT` set to
the absolute project directory. Preflight and inspect any authored code.
Host-native search, model calls, custom code and shell commands are outside
the Python tool guard. Enforce the same scope in the host. Never use these to
bypass policy. Do not print secrets.

For `single_pass` and `blind_only`, dispatch each scheduled assessment role
once per stage, including criteria, viewer, reviewer and any arbiter. Bundle
all versions and checks. Use the canonical labels `om-criteria`, `om-viewer`,
`om-reviewer`, `om-arbiter` and `om-unit:<unit ID>` for separate unit acceptance.
Recover saved task results on restart or missing usage. Resume the frozen
assignment for corrections before submission. Never spawn a replacement for
a malformed answer. A failed or incomplete verdict blocks delivery. Pause and
surface the defect instead of retrying. Only an explicit user extension permits
another pass. Technical checks and the author's own edits do not dispatch agents.

Before each delegated or external call reserve a bounded estimate with
`key = lib.execution_limits.reserve(project, stage, tokens=maximum, cost=usd, label=role)`.
Pass a stable `task_id` and positive `attempt` on delegated reservations to block duplicate dispatch.
Afterwards call `settle(project, key, tokens=actual, cost=actual_usd)` when known.
Supply only reported fields. Optional `model`, `input_tokens`, `cached_input_tokens`,
`output_tokens`, `image_tokens` and `audio_tokens` can overlap. Use the provider total for `tokens`.
Use `python -m lib.production usage ID --details` to reconcile holds and receipts.
If a charge arrives later, use its original `reservation_id` to settle only
the missing total. Never dispatch the task again to recover a receipt.
Use `status ID --brief` for polling only. Read full status before dispatch.
Keep estimates if interrupted or unreported. Do not count registered tool
execution twice. Report unmetered host usage separately. For hard token limits
require a known host bound before dispatch. These counters cannot meter a
client's hidden reasoning or guarantee external billing.

Stop on repeated failure, ambiguity or exhausted limits. Present the best
available version, remaining gap and cost to continue. A repeated failed test
requires independent arbitration or a user decision. An arbiter cannot approve
work. Keep prior attempts. Only for an explicit bounded user extension call
`authorize_extension(project, stage, user_decision=words, revisions=1)`
(or add specific `calls`, `cost`, `minutes`, `tokens`, `returns`). Never reset a
counter, change IDs or drop a required check to escape a pause.
