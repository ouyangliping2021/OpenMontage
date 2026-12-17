# Multi-agent production

The executive producer (EP) is the host session. It owns intake, routing,
preflight, budget, approvals, checkpoint writes and delivery. Read the active
manifest and EP skill. Use its stage order, including custom stages. Enforce
this protocol at every stage, including research and publish. A director's
own QA and automated probes are useful prechecks. Only the independent
reviewer may accept the work.

## Host dispatch

Use the roles in `orchestration` with the host's native delegation tool.

* **Codex** loads `.codex/agents/om-*.toml` in a trusted project. Explicitly
  request the named custom agent, with no inherited conversation (use
  `fork_turns="none"` where available). Verify fresh context is supported.
* **Claude Code** loads `.claude/agents/om-*.md`. Use the Agent tool with
  the named subagent type and the packet as its prompt. Use a new task,
  never fork or resume. Restart the host after adding roles if needed.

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
`id` from the native task and `context` equal to `fresh` only when verified.
Use the host session identifier for `coordinator`. The following is the
handoff sequence. Variables named for people and their responses come from
actual host calls between Python operations. Python never invokes a model.

```python
from lib.independent_review import StageReview
from lib.checkpoint import write_checkpoint

# project is the Path returned by init_project. Write in_progress on entry.
run = StageReview(project, stage)
request = run.criteria_packet(brief)
# Send request to om-criteria. Receive designer and criteria.
assignment = run.freeze(request, criteria, host=host, coordinator=session_id,
                        designer=designer)  # host is "codex" or "claude-code"
# Send assignment to om-director. Receive director and artifacts.
run.submit(director, artifacts)
if stage == "compose":
    viewing = run.blind_packet()
    # Send viewing and the matching media attachments to om-viewer.
    run.record_blind(viewer, observations)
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
# Determine gated from the manifest and current checkpoint policy.
status = "awaiting_human" if gated else "completed"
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
* **om-viewer** follows [blind viewing](audience-blind-review.md) on every
  compose attempt. Attach the files under `run.attempt / "media"` by alias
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
