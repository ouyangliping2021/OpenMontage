# Independent skills and tool operations

A skill is a creative assignment for the host agent. A tool operation executes code.
A unit is a version of either assignment inside one existing production step. Use
units for results that merit separate reuse, independent acceptance or revision.
A zoom adjustment and a color value can remain parameters of a single assignment.
An existing project keeps its checkpoint, Backlot, budget and approval rules.

## Discover one contract

```bash
python -m lib.production catalog --skill shot_selection
python -m lib.production contract video_compose
python -m lib.production contract video_compose burn_subtitles
python -m lib.production packet shot_selection - --technique archive_match <<'JSON'
{"slot":"opening reveal","candidates":[{"id":"pier","in":3,"out":7}]}
JSON
python -m lib.production validate shot_selection - --technique archive_match <<'JSON'
{"slot_id":"opening","asset_id":"pier","in_seconds":3,"out_seconds":7,"rationale":"The pan reveals the same landmark as the preceding still."}
JSON
```

The skill packet points to the relevant guide, required input and output fields,
the professional check and a correction strategy. The host reads the guide and
performs the work. Validation checks structure. Professional acceptance still
requires evidence. A packet grants no network, media, model or release permission.

Tool contracts describe the dispatch parameters, JSON input and result data,
verification, effects, pricing policy and job identity. Native ToolResult also
carries success, error, artifacts, cost_usd and from_cache. Optional data fields
depend on the operation or provider. Models can add fields. The chosen endpoint
also validates its own payload. Do not log credentials or private URLs in requests.

## Reuse a director's technique

The [technique registry](../skills/techniques.json) holds methods and rejection conditions. The [inventory](SKILL_COVERAGE.md#independent-techniques) lists all
140 methods. They extend shared skills and use those skills’ input fields,
deliverables and revision instructions. A dynamic step can opt into one method
per skill with `techniques: {shot_selection: archive_match}` alongside
`skills: [shot_selection]`. Undeclared and mismatched methods fail before work.
Never send a workflow's gate instructions
or the creator's private reasoning to the unit reviewer.

For projects with scoped operations, check the current operation list before
creating the plan. Image adapters with a generation mode now expose `generate`
and `edit` explicitly. Replace a previous broad `run` entry for such an adapter
when authoring a new plan. Use `contract TOOL` to see its exact dispatch fields.
Unscoped calls retain each adapter's native behavior.

- `music_library.scan` skips duration probes. `clip_search.get` and `stats`
  read the catalog without loading vectors. Row counts describe metadata,
  independently of vector index health.
- `video_analyzer.assemble` accepts a source label, ordered scene ranges and optional
  frame records and transcript. It reads no media and returns evidence in memory.
- `silence_cutter.mark` returns `silences`. Pass `silences: {$from: pauses.silences}`
  to `remove` or `speed_up` on the same source after approval.
- A stitch preflight such as `plan_stitch` and an Ideogram `quote` each need
  their own permission. Neither result fulfills a render request.

Every unit tool call and every operation-scoped call validates the result.
Provider metadata alone fails. A negative finding or an empty search may be
valid evidence. Review the actual content before accepting it.

## Choose a plan

```bash
python -m lib.production check examples/production/atomic-talking-head.yaml
python -m lib.production check examples/production/atomic-documentary.yaml
```

These plans illustrate routing. Bind actual materials, intent, rights and timing
before initialization. Auto steps list approved skill IDs and tools.
Optional `operations` maps a listed tool to exact operation IDs. Without a map,
the existing whole-tool policy applies. For a scoped call pass the dispatch fields
shown by `contract`. The unit runner inserts them automatically. A tool with one
unbranched entry uses `run`.

- Scoped selector `rank` compares local metadata only. It does not probe providers,
  upload files or promise availability. Actual execution needs separate approval.
- Scoped local library reads require explicit project or approved material paths.
  An inventory is not a license. Local export_bundle needs a fresh directory
  under the project exports folder. It never authorizes external publication.
- Use `search` to obtain candidates before an authorized `download`. The Pexels,
  Pixabay and Freesound adapters accept a zero-based candidate_index. Search results
  can change. Recheck downloaded identity, attribution and permitted use.
- Video analysis accepts an existing transcript with segments and scenes with
  start_seconds and end_seconds. Bind them to the same version of the source.

## Execute, accept and revise a unit

Start the existing stage and follow its independent criteria procedure first.
Send each message as JSON or YAML to `python -m lib.production unit PROJECT FILE`.
Use `-` for stdin. Replace the sample identities with real task IDs. The host
must attest fresh contexts and meter its own calls under the project limits.

```yaml
action: start
unit: pier
actor: director-task-id
skill: shot_selection
inputs:
  slot: opening
  candidates: [{id: harbor, in: 3, out: 7}]
```

Submit the creative result. Include actual files under the project in `files` when
applicable. Use `source_files` at start for additional original inputs that need
content tracking. Keep originals and prior attempts at different paths.

```yaml
action: submit
unit: pier
revision: 1
actor: director-task-id
output:
  slot_id: opening
  asset_id: harbor
  in_seconds: 3
  out_seconds: 7
  rationale: The landmark becomes visible before the cut.
```

Deliver only the returned evidence packet to a fresh reviewer. The host checks
the actual identity and isolation. Never fabricate a verdict. Use `inspect` with
the unit name and revision to recover a packet. The decision has this shape.

```yaml
action: review
unit: pier
revision: 1
actor: fresh-review-task-id
context: fresh
receipt: COPY_FROM_SUBMISSION
passed: false
evidence: At 00:06 the foreground truck obscures the landmark before the cut.
```

A rejected unit returns feedback via `action: feedback`, unit and revision. Start
the same assignment with `retry: 1` to replace revision 1. The next submission
uses revision 2. Check the provider job before retrying interrupted work.
The configured revision cap and authorized extensions apply. Each decision uses
a fresh reviewer ID. Local code validates the ID, attestation and packet digest.
It cannot authenticate the host's real session.

An accepted result is reusable in the same step. A later request can read
`{"$from":"pier.asset_id"}` inside inputs or specify `requires: [pier]` for
an ordering dependency. Cross-step results travel as ordinary checkpoint outputs.
Changing a parent invalidates its consumers. Unrelated accepted units remain
available. Recover the current state with `python -m lib.production status PROJECT`.

For a tool use `tool` and `operation` instead of `skill`. The start command runs
the tool once and returns a packet for review. A failed operation cannot be passed
off as a creative submission.

```yaml
action: start
unit: inspect_sound
actor: editor-task-id
tool: audio_probe
operation: run
inputs:
  input_path: /absolute/path/to/approved/file.mp4
```

Every started unit must pass before the stage advances. A successful unit never
approves a stage, releases an export or replaces independent playback review.
The opt-in ledger uses the existing project execution journal. Legacy projects
without units continue to work. Run `python -m pytest tests/lib/test_atomic_work.py`
for offline coverage of the six boundaries and real FFmpeg processing.

## Local trim and inspection

The [trim plan](../examples/production/trim.yaml) scopes the three operations below.
For a standalone tool check outside a project, supply an existing local recording
and an unused output path. In a project use the production CLI to bind calls to
the active step and its budget.

```python
from tools.tool_registry import registry

registry.ensure_discovered()
cut = registry.get("video_trimmer").execute({
    "operation": "cut", "input_path": "recording.mp4", "output_path": "preview.mp4",
    "start_seconds": 0, "end_seconds": 6,
})
if not cut.success:
    raise RuntimeError(cut.error)
sound = registry.get("audio_probe").execute({"input_path": "preview.mp4"})
samples = registry.get("frame_sampler").execute({
    "input_path": "preview.mp4", "strategy": "count", "count": 6, "output_dir": "samples",
})
print(sound.success, samples.success)
```
