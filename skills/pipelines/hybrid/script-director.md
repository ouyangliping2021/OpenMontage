# Script Director - Hybrid Pipeline

## Independent techniques

| Technique | Skill | Method | Reject when |
| --- | --- | --- | --- |
| `illustration_boundary` | `broll` | Mark transitions from direct evidence to illustrative imagery and preserve attribution in the surrounding language. | An illustration appears to document an event that was never recorded. |

## When To Use

This stage maps the story across source-led beats and support-led beats. You are deciding where the source carries the message and where support assets clarify it.

## Prerequisites

| Layer | Resource | Purpose |
|-------|----------|---------|
| Schema | `schemas/artifacts/script.schema.json` | Artifact validation |
| Prior artifact | `state.artifacts["idea"]["brief"]` | Anchor medium and deliverable mix |
| Tools | `transcriber`, `scene_detect`, `audio_enhance` | Optional source analysis |

## Process

### 1. Mark Source-Led Versus Support-Led Beats

For each section, state whether it is:

- carried by source dialogue or footage,
- carried by narration,
- carried by diagrams or overlays,
- carried by text only.

### 2. Use Source Speech When It Is Better Than Rewriting

If the supplied footage already contains strong lines, use `transcriber` and keep the authenticity. Do not replace good source material with unnecessary narration.

### 3. Use Support Only To Clarify

Support-led beats should answer:

- what is not visible,
- what needs summarizing,
- what needs emphasis,
- what changes for a different platform.

### 4. Use Metadata For Structure

Recommended metadata keys:

- `anchor_sections`
- `support_sections`
- `narration_sections`
- `required_support_assets`

### 5. Quality Gate

- source-led beats are clearly marked,
- support-led beats are justified,
- the script does not depend on fake or unavailable assets without saying so,
- the structure can produce the intended deliverables.

### Mid-Production Fact Verification

Apply `evidence_trace` to uncertain claims, including numbers, dates and attributions.
Use the supplied source or existing research brief first. Preserve quoted speech.
Record the locator in the decision log under `visual_accuracy_check`. Search only
for unresolved gaps when the host authorizes it. Flag or omit unverified additions.

## Common Pitfalls

- Rewriting strong source dialogue into weaker narration.
- Adding diagrams or cards where the footage already explains the point.
- Hiding unsupported requirements until asset generation.

---

## Gate Reminder (Binding)

After independent acceptance, stop at `awaiting_human`. Follow the [per-stage approval rule](../../../PIPELINE_GUIDE.md#per-stage-approval).
