# Multi-agent production

The executive producer (EP) is the host session. It owns intake, routing,
preflight, budget, approvals, checkpoint writes and delivery. For Auto and Direct read
[adaptive production](adaptive-production.md) and dispatch only roles scheduled
by the current step. Skip delegation for local steps. For fixed pipelines,
read the manifest and EP skill and use all stages, including research and publish. A director's
own QA and automated probes are useful prechecks. Only the independent
reviewer may accept the work.

For Auto and Direct a director reads the named reusable guides and
`skill_contracts` in its packet. Follow only assigned outputs and checks.
Fixed stage examples never create extra approvals, steps or permissions.

## Host dispatch

Skip this protocol for `local` delivery. For `blind` delivery, only the viewer
is delegated. The project marker records orchestration support. The compiled
step determines which roles run.

On Auto 1.1+ and Direct 1.3+ use [single-pass reservations](adaptive-production.md#costs-and-stops)
before each dispatch. Send all versions in one task per scheduled role per stage.
Read existing results on resume. Never repeat a viewer, reviewer, criteria or
acceptance task automatically. Pause on a sealed rejection. This takes precedence
over generic retry guidance below.

Use the scoped roles below or the fixed manifest’s `orchestration` roles. The host coordinates each task through
its own tools. Check the actual session before dispatch. A profile file
alone cannot establish that a task has a new context or a distinct ID.

| Client | Project role location | Dispatch |
| --- | --- | --- |
| Codex | `.codex/agents/om-*.toml` | Request the named agent without inherited conversation. Use `fork_turns="none"` where available. |
| Claude Code | `.claude/agents/om-*.md` | Use Agent with the named subagent type. Never fork or resume. |
| Cursor | `.cursor/agents/om-*.md` | Select the named subagent in Agent mode. Check read-only permissions. |
| GitHub Copilot | `.github/agents/om-*.agent.md` | Delegate by role or open a separate session. Switching agents in the same chat preserves history and is insufficient. |
| Gemini CLI | `.gemini/agents/om-*.md` | Use a new invocation of the local subagent in a trusted project. |
| OpenCode | `.opencode/agents/om-*.md` | Use a new subagent task. Inspect the effective permissions with `opencode agent list`. |
| MiniMax Code | [Local plugin](../../integrations/minimax-code/agents/) | Follow the [MiniMax Code protocol](minimax-code.md). Start a foreground `task` for `openmontage:<role>` and record its child session ID. |

### Other clients, including custom runners

1. Read [AGENT_GUIDE.md](../../AGENT_GUIDE.md) as coordinator. Use the
   manifest role ID to export one prompt. For example,
   `python scripts/agent_roles.py --role om-reviewer` emits one JSON role.
   If the client has no predefined roles, use its generic task tool or a
   completely separate session for each call. Give that task only the exported
   instructions, the referenced skill and its scoped packet. Never pass the
   entire role catalog, previous chat, automatic memory or other results.
2. Enforce the role's `access` through the host. `packet` permits only its
   skill, packet and attached media. `evidence` adds read-only source
   inspection. `production` permits the director's approved tools and output
   writes. Do not authorize nested delegation or extra spending.
3. Obtain the real task or session ID for every role. When using
   `isolated-session`, use a fresh session for each invocation, including
   retries, and return only its structured response to the EP. A fresh title,
   an in-chat persona change or a fork sharing history fails this requirement.
4. Before dispatch or paid work, call `validate_host` with observed values.
   Record the same report with `freeze`. Use a short lowercase client ID
   and choose `subagent` or `isolated-session`. Do not report capability
   flags as true if unavailable or unknown.

```python
from lib.independent_review import validate_host

host = validate_host({
    "name": client_id,
    "dispatch": dispatch_mode,
    "fresh_context": verified_fresh_context,
    "task_ids": exposes_task_or_session_ids,
})
```

Follow [context isolation](context-isolation.md). Check permission to delegate
and the availability of fresh tasks **before spending**. Tell the user if the
host needs delegation enabled or explicitly requested. If a role, fresh
context, task ID or required evidence is unavailable, report which one, save
progress and pause. Never substitute the EP, a repeated task, a fabricated
ID or a simulated run. Separate agents can use the same model. Disclose
shared model or filesystem limitations. Close finished tasks to free slots.

## Intake and handoffs

Use [creative intake](creative-intake.md). Preserve the user's words in
`request`. State `intent` and `audience` concisely. Include optional string
lists `constraints` and `assumptions`. After plan approval use the approved
strategy's exact intent and audience. Show assumptions at the plan gate.

Use `init_project` first. A new production has `review_mode: multi-agent`.
Keep one EP writing records. Each delegated identity is a dictionary with
`id` from the task or session and `context` equal to `fresh` only when verified.
Use the host session identifier for `coordinator`. The following is the
handoff sequence. Variables named for people and their responses come from
actual host calls between Python operations. Python never invokes a model.

```python
from lib.independent_review import StageReview
from lib.checkpoint import write_checkpoint

# project is the Path returned by init_project. Write in_progress on entry.
run = StageReview(project, stage)
request = run.criteria_packet() if run.plan else run.criteria_packet(brief)
# For full, ask om-criteria. For blind or final the EP authors tests and designer is None.
assignment = run.freeze(request, criteria, host=host, coordinator=session_id,
                        designer=designer)  # host is the validated capability report
# For full, dispatch om-director. For blind or final the EP creates the work and director is None.
# For artwork.per_scene the assigned author follows docs/visual-workflow.md
# in artwork.stage. Relay assignment.director verbatim when present.
# Only compose submits all studies[output_path][scene_id] together.
# One author self-check before any independent viewing. Include actual frame proofs.
if assignment.get("artwork", {}).get("proof_per_export"):
    run.submit(director, artifacts, artwork=studies)  # see adaptive-production.md
else:
    run.submit(director, artifacts)
if run.blind:
    viewing = run.blind_packet()
    # Send viewing and the matching media attachments to om-viewer.
    review = run.record_blind(viewer, observations)
# Determine gated from the manifest and current checkpoint policy.
status = "awaiting_human" if gated else "completed"
if run.viewer_only:
    # The host compares observations to the brief. Pause if the cut needs changes.
    if not host_accepts_viewing:
        status = "failed"
else:
    packet = run.review_packet()
    # Send packet to a new om-reviewer. Receive reviewer and result.
    review = run.record(reviewer, result)
    if stage == "compose":
        final = artifacts["final_review"]
        final["checks"]["creative_strength"] = review["creative_strength"]
        if review["decision"] != "pass":
            if final["status"] == "pass":
                final["status"] = "revise"
            final.pop("recommended_action", None)
    if review["decision"] != "pass":
        status = "failed"
write_checkpoint(project.parent, project.name, stage, status, artifacts,
                 review=review, human_approval_required=gated, cost_snapshot=cost_snapshot)
```

* **om-criteria** follows [acceptance criteria](acceptance-criteria.md).
  Freeze before dispatching the director. Never let the director design its
  own acceptance tests.
* **om-director** reads the assignment's director skill, Layer 3 skills, and
  [creative strategy](creative-strategy.md). Respect the supplied production
  limits. Ask the EP for missing inputs or consequential choices before
  acting. Produce the declared artifacts including custom deliverables.
  Return the renderer's technical review unchanged. Leave the final
  creative verdict to the independent reviewer. Do not publish externally.
* **om-viewer** follows [blind viewing](audience-blind-review.md) when
  `run.blind` is true. Attach the files under `run.attempt / "media"` by alias
  without exposing their original paths. If the host cannot play video,
  use the existing `frame_sampler` at regular intervals across the entire
  export and supply neutral timed audio evidence where needed. Disclose
  sampling and pause if timing, sound or any decisive effect remains unclear.
  **om-reviewer** follows [independent review](independent-reviewer.md).
  Only release the review packet after saving all blind observations.
* **om-arbiter** only handles disputes under [arbitration](review-arbitration.md).
  The EP routes failures, maintains versioned media and presents evidence.
  The EP cannot upgrade any decision.

At a human gate follow [checkpoint protocol](checkpoint-protocol.md). End the
turn. On approval write completed with the same reviewed content, the same
review and `human_approved=True`. The proposal approval block can be filled
in. Changed work needs a new round. Publish reviews cover the release plan
and exact exports before any external side effect. Respect release permissions.

## Resume and cost

Reopen `StageReview(project, stage)` at the latest round. Files under
`reviews/<stage>/<round>/` are write-once. Read the saved criteria, submission,
blind observations and verdict to resume the next missing handoff. Never
expose the folder to a reviewer. Use the same frozen tests on retries with
unchanged inputs. Start fresh agents and a new round with `freeze`. Reuse
approved media if unchanged. Count delegation, research, inspection and
regeneration against applicable time and cost limits. Stop on the strictest
limit and report unresolved risks. No warning can waive a failed check.

Projects initialized before this protocol keep their existing checkpoint
contract. Disclose legacy status on resume. Use a new project ID for a
fully audited run. The framework smoke fixture and explicitly labelled
simulations are for testing only.


## Maintaining the profiles

Edit [agent-roles.json](agent-roles.json) and the linked skills. Run
`python scripts/agent_roles.py --sync` to regenerate project profiles and
`python scripts/agent_roles.py --check` to verify them. Add a profile format
only when the host benefits from native discovery. A new host using the
portable role export needs no Python or pipeline changes.
