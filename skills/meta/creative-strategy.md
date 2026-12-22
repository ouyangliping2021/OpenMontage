# Creative strategy and review

> For Auto and Direct, record the chosen strength and observable test in
> the [plan](adaptive-production.md). Compare treatments only where useful.
> Skip fixed artifacts and proposal counts. Use the plan’s actual step names
> when routing failures. Keep the same evidence standard at delivery.

Use this skill throughout every video production. The agent makes the creative
judgment. Checkpoints remember the approved test and the consequences of the
agent's verdict. Follow the active plan, preflight, budget, decision log and human approval gates.

## Before choosing a treatment

1. Start from the request. Use `creative-intake.md` or the reference/source
   analysis route. State what this particular audience should understand,
   feel or do differently. Distinguish user constraints from inferences.
2. Find the material's potential. Point to a concrete contradiction, revealing
   detail, demonstration, performance or sound the audience can experience.
   Cite a research finding or source timecode when available. Identify what
   would make the obvious treatment fall flat.
3. Compare genuinely different ways to express it. Use existing
   concept options or angles where helpful. Respect any required counts. For
   a fixed brief, compare choices *within* it, such as where to enter a scene.
   Compare the audience payoff, risk and feasibility of each. Changing fonts,
   models or runtimes alone does not create a new treatment.
4. Pick **one core strength**. Explain why it matters more to this audience
   than the alternatives. Define an observable success test and what would
   falsify it in the finished piece. Avoid unverifiable predictions about
   viewer reactions or engagement.
5. Choose the strategy that makes the strength perceptible. Then independently
   plan the production method within the approved constraints. Identify the
   decisive beat, how to build it and how to test it cheaply. Tool availability
   constrains the plan without deciding the creative goal.

## Record the strategy

State the tradeoff, recommendation and test. In Auto and Direct, use the
approved plan's `core_strength` and `success_test`. Preserve that test even
for a precise edit, such as whether a reaction remains visible after a trim.

For a fixed proposal or idea gate only, write
`creative_strategy` alongside `proposal_packet` (proposal) or `brief` (idea) in
both the awaiting and approved checkpoints. Align it with the user's selection
before approval. Follow `schemas/artifacts/creative_strategy.schema.json`.
Example for a short about a lighthouse:

```json
{
  "version": "1.0",
  "intent": "Make the work of keeping a light alive visible.",
  "audience": "Visitors who assume a lighthouse runs itself.",
  "creative_potential": "A reliable beam makes its absence visible.",
  "approaches": [
    "Follow a maintenance shift for clarity, at the cost of suspense.",
    "Break a familiar rhythm to create suspense, risking a confusing blackout."
  ],
  "core_strength": "The audience can notice the danger before anyone explains it.",
  "strategy": "Let the viewer predict the next sweep, withhold it, then reveal the keeper.",
  "success_test": "Two regular sweeps establish a pulse. On the third, the horizon stays visible but unlit before the first explanatory line.",
  "production_method": "Match two shots on the beam, hold the same horizon, then cut to footsteps. Check the muted rough cut for a legible missed beat."
}
```

## During production

Carry the approved strategy into each assignment. Identify which line,
shot, performance, cut or sound carries the test. Protect that beat when
shortening or revising. Use available tools and approved samples to verify the
riskiest assumption before scaling. Re-plan routine execution autonomously.
Ask before changing the approved direction, provider, runtime, cost or scope.
Keep the delivery promise, taste profile and technical checks in force.

## Watch the actual export before delivery

For `review_policy: local_delivery`, the author watches the export against the
plan, repairs defects and saves the [local report](adaptive-production.md).
For `blind_only`, collect the anonymous observations, compare them to the
brief and save the viewing receipt. In either case skip the independent
review instructions below.

When blind viewing is scheduled, collect [blind observations](audience-blind-review.md)
from a fresh viewer first. Send the approved test and any required observations
to a separate [independent reviewer](independent-reviewer.md). The reviewer must
review every deliverable at playback speed, with its intended framing and
sound. Revisit the decisive passage and inspect the lead-in and aftermath.
Use timed frame sequences and audio inspection if playback is unavailable and
these actually resolve the test. Disclose limits. If the effect cannot be
judged, leave compose incomplete and request the missing inspection. Never
invent observations or infer artistic success from a script, a preview, a
file's existence or a passing automatic probe.

Keep the renderer's technical checks in `final_review`. Add
`checks.creative_strength` after viewing. Copy `core_strength` and
`success_test` verbatim from the approved strategy. For each output use its
exact `render_report.outputs[].path` and actual timecodes. Describe what
was seen or heard, including counterevidence. Explain why it passes or misses.
For example, if the edit cuts too early:

```json
{
  "core_strength": "The audience can notice the danger before anyone explains it.",
  "success_test": "Two regular sweeps establish a pulse. On the third, the horizon stays visible but unlit before the first explanatory line.",
  "evidence": [
    {"output_path": "renders/v1.mp4", "at_seconds": 4, "observation": "The beam crosses the window for the second time, two seconds after the first."},
    {"output_path": "renders/v1.mp4", "at_seconds": 5.5, "observation": "We cut to the keeper before the expected third sweep at 6s."}
  ],
  "verdict": "execution_gap",
  "reason": "The pulse is clear, but the cut hides the missed sweep.",
  "return_to": "edit",
  "next_change": "Hold the horizon until 7s. Delay the keeper and narration, then check the break in rhythm again."
}
```

Ask whether perfect execution of this treatment would deliver the intended
benefit. Choose a route from evidence, never from the cost already sunk.

Use only real steps from the current assignment for `return_to`. In Direct the
only target is `compose`. If a change would invalidate the frozen plan, pause
for a new decision and preserve the original. For a fixed workflow use its
assigned planning gate for a change of strategy.

| Verdict | Action |
| --- | --- |
| `execution_gap` | Keep the strategy. Re-plan the method at the earliest affected execution step, including compose itself. Name that stage in `return_to` and a concrete fix in `next_change`. Recommend `revise_execution`. |
| `strategy_gap` | Even a flawless version misses the intent. For example, suspense cannot teach maintenance staff a repair procedure. Identify the actual step that owns the treatment. Specify the alternative approaches to explore in `next_change`, compare them again, select the strength and seek fresh approval. Recommend `rethink_strategy`. |
| `holds` | Omit `return_to` and `next_change`. Only advance if all other checks also pass. Never promote a technical `revise` or `fail` to `pass`. Respect the delivery gates. Publication needs separate authorization. |

For either gap, set `final_review.status` to `revise` (preserve a harder
`fail`). Write a **failed compose checkpoint** with both `render_report` and
`final_review`. See `checkpoint-protocol.md` for resume and history. Explain
the evidence, route and cost impact to the user. Reuse unaffected materials,
keep rejected renders versioned, and rewatch the new export. Respect the
strictest revision, send-back and budget limits. If exhausted, stop and
present the unresolved choice. A warning never substitutes for a passing test.
