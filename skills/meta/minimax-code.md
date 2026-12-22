# MiniMax Code host protocol

Use this from the main `mcode` session in the OpenMontage checkout. Follow
[the common protocol](multi-agent-orchestration.md) for required roles.
For Auto or Direct, use [the step policy](adaptive-production.md) and
`python -m lib.production status ID`. Reserve bounded usage before each task.
A local step has no child. For blind, dispatch only the viewer and save the
viewing receipt as described in the common protocol. For final, dispatch the reviewer and any scheduled
viewer. For full, dispatch separate criteria and director tasks as well. A child
assigned `openmontage:om-*` follows only its own instructions and packet.

## Preflight

1. Select the local `openmontage` plugin in a new standard session. Check
   `mcode plugin list -m local --json` for the active profile. Expect
   `openmontage@local`, enabled, five agents and one skill. Confirm the
   scoped names below in the active tool context. See the
   [installation guide](../../README.md#minimax-code) if any are missing.
2. Confirm permission to delegate. Check the actual `task` contract for
   fresh children without parent history, the effective role tools and
   access to original evidence. Check that completed tasks report child
   session IDs. The coordinator ID comes from the host's session identity
   reminder or session metadata. Never use the literal alias `me`.
3. Run `validate_host` with `name="minimax-code"`, `dispatch="subagent"`
   and the verified `fresh_context` and `task_ids` flags. Use this report
   in `freeze`. If uncertain, stop before production or spending. Report
   any shared-model or shared-filesystem limitations. A tool allowlist
   cannot restrict which paths `read` can see.

## One foreground task per handoff

| Native task target | Supply | Return to the coordinator |
| --- | --- | --- |
| `openmontage:om-criteria` | `run.criteria_packet(brief)` | Criteria for `run.freeze` |
| `openmontage:om-director` | Assignment returned by `freeze`, approved inputs, output location and limits | Stage artifacts for `run.submit` |
| `openmontage:om-viewer` | `run.blind_packet()` and anonymous media only | Timed observations for `run.record_blind` |
| `openmontage:om-reviewer` | `run.review_packet()` and referenced evidence | Verdict for `run.record` |
| `openmontage:om-arbiter` | Anonymized dispute and competing evidence | Resolution for `run.arbitrate` |

Use [the adapter](../../lib/minimax_code.py) to prepare the native `task`
arguments. The host makes the tool call and supplies its real return value.
Keep the selected model and effort settings. Never use `task_append`, resume,
fork or send the parent transcript. Repeat this pattern for each role and
each attempt, including retries.

```python
from lib.minimax_code import task_arguments, task_actor

packet = run.criteria_packet(brief)
call = task_arguments("om-criteria", packet)
# The coordinator invokes the native task tool with call as its arguments.
# native_result is the host's complete tool result or its native text envelope.
designer = task_actor("om-criteria", call, native_result, fresh_context=verified_fresh_context)
# Parse the child's answer separately as criteria. Stop on missing evidence or ambiguity.
assignment = run.freeze(packet, criteria, host=host, coordinator=session_id, designer=designer)
```

Use the exact tool arguments and the matching host result. Prefer structured
`details` with status `succeeded`, matching requested and resolved names,
and `sub_session_id`. When only the native text envelope is available, use
the outer `<task_result ... session_id="...">` with the original invocation.
The text envelope attests to the session only. Confirm role resolution in
the host before using it. Never extract identity from the child's prose,
JSON answer, a task title or a new `task_id` on a reused session. Reject
errors and background start notifications. Task completion alone cannot
approve a stage. Follow the evidence and human gates in the common protocol.

## Anonymous media in a text prompt

The native `task` schema accepts text. When the host cannot attach media
directly, create an empty `scratch/om-view-<uuid4().hex>/` under the checkout
for this viewing. Copy only the aliases from `run.attempt / "media"` into
it. Write `index.json` there, keyed by alias, with only neutral relative
media paths and timing. Use the standard `frame_sampler` on the aliases
for regular, full-duration coverage if playback is unavailable. Store
samples under the same random directory. Include timestamps and any
needed neutral audio evidence. Check for leaked names and metadata.

Pass the relative POSIX index path as `media_index` to
`task_arguments("om-viewer", run.blind_packet(), media_index=index_path)`.
The viewer reads only the supplied media and index. Never pass a project
path, creative test or producer commentary. Remove the temporary copies
after recording the observations. Keep the original review records intact.
Disclose sampling. Pause if the viewer cannot judge a decisive sound,
motion or timing detail. Do not upload media to a service without permission.

## Compatibility

Local plugin discovery was checked with `@minimax-ai/code` 0.8.9. See the
official [plugin reader](https://github.com/MiniMax-AI/minimax-code/blob/main/packages/local-runtime-v2/src/service/plugin-system/plugin/package/agent/minimax.ts),
[task contract](https://github.com/MiniMax-AI/minimax-code/blob/main/packages/agent-tools/src/desktop/builtin-defs.ts)
and [task receipts](https://github.com/MiniMax-AI/minimax-code/blob/main/packages/agent-tools/src/desktop/local-task.ts).
If native plugin agents are unavailable, use the [portable role protocol](multi-agent-orchestration.md#other-clients-including-custom-runners)
only with verified isolation, permissions and distinct IDs. Record the
actual dispatch mode. Never label a generic task as a scoped plugin agent.

For unresolved choices, follow `skills/meta/creative-intake.md`. Include
`ask_user` in available_tools only if exposed by this session. Call the
actual `ask_user` with the questionnaire arguments from `python -m lib.production intake`.
Wait for user answers. Fall back to direct conversation in noninteractive hosts.
