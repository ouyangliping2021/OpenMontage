# Adaptive production

Use this contract for Auto and Direct. When delegated an individual step,
stay inside the assignment. The host alone handles planning and checkpoints.

## Direct the image before scaling up

For original visual work, write three short decisions in `visual_direction`
before the first shot. Tie them to this viewer and the core strength. Name the
subject, light and materials in `art`, the change in attention through a move,
cut or deliberate hold in `camera`, and the hierarchy and omissions in
`graphics`. For each distinct setup, adapt those choices in the existing shot
instructions or generator prompt. Reuse a setup across related shots. Do not
send the entire review rubric to each image, audio or research task.

New Standard and Pro Auto projects with authored visuals get a
`visual_preview_stage` in `check`. Prefer a `feasibility_test` in the first
visual step when making original footage. Otherwise use the scheduled step,
which may be compose itself. No new stage, model or role is required.

1. After `start` and any required criteria freeze, read `visual_preview`. If
   needed, make one short, cheap trial in the project's `previews/` folder.
   Use an absolute output_path with tools. For example, inspect two seconds
   at low resolution or animate rough blocking locally within permissions.
   Keep sparse and crowded moments visible. Watch muted at phone width.
2. Have the host run `python -m lib.production preview ID FILE.yaml` using
   the actual clip, two distinct in-range seconds and three observations.
   See [the example](../../examples/production/preview.yaml). If the shot
   fails, use `decision: revise` and name the smallest fix in `change`.
   Stop at the existing revision or budget limit. Never relabel a rejected
   clip. Retest only the affected section.
3. Once ready, carry the `reuse` notes into production. Check each new setup
   for drift against the accepted sample. Reuse it for audio-only fixes.
   Keep the trial file intact, outside renders. A changed file, approved
   media selection or rejected visual criterion requires a fresh check.
   Apply the same rule before running custom code outside the tool guard.

The rehearsal is production work. Independent final review still requires
timed evidence from the actual export. A custom direction can opt Lite or
Direct into the final checks without adding a rehearsal. See
[independent reviewer](independent-reviewer.md).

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
Every plan ends in `compose`, which can simply verify an existing render.
Do not add a release step. Keep the named pipeline guides for fixed mode.

1. Pick [methods](production-method.md) by beat. Inspect [local inputs](materials.md)
   and choose a [research policy](adaptive-research.md). Default to no searches
   when evidence is sufficient. Use critical review for consequential facts.
2. Start from the nearest [example](../../examples/production/). Write YAML
   with the exact request, viewer intent, audience, constraints, assumptions,
   core strength and success test. Declare material paths, runtime, output
   targets, level and limits. Declare each step's goal, short skill IDs, tools,
   inputs from earlier outputs and unique outputs. A step's tools list is
   an allowlist. `research` produces `evidence_notes`, `compose` produces
   `render_report` and `final_review`. Canonical artifact names require their
   existing schemas. Use compact custom artifacts for other work.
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
| final | Host freezes tests and makes the export | Fresh reviewer, plus a viewer when scheduled |
| full | Fresh criteria designer and fresh director | Fresh reviewer, plus a viewer when scheduled |

Lite defaults to no blind pass. Standard defaults to blind viewing at delivery.
Pro requires full separation on all steps and blind viewing at delivery.
Critical steps and deep research always use full separation. For final and full
use [host dispatch](multi-agent-orchestration.md). Call `run.criteria_packet()`
without a brief. For final use `designer=None` and `run.submit(None, artifacts)`.
For full use real distinct tasks. In either case check `run.blind` before
calling the viewer. The reviewer must inspect the actual file and reference
the frozen `target.core_strength` and `target.success_test` verbatim.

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
limits. Keep creative approval, blind viewing and final delivery checks intact.

## Costs and stops

Use `python -m lib.production tool ID NAME INPUT.json` or
`lib.production.execute_tool(project, name, inputs)` for registered tools.
Bind direct calls with `project_scope(project)` or `OPENMONTAGE_PROJECT` set to
the absolute project directory. Preflight and inspect any authored code.
Host-native search, model calls, custom code and shell commands are outside
the Python tool guard. Enforce the same scope in the host. Never use these to
bypass policy. Do not print secrets.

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
