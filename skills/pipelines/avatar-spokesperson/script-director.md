# Script Director - Avatar Spokesperson Pipeline

## Independent techniques

| Technique | Skill | Method | Reject when |
| --- | --- | --- | --- |
| `mouth_friendly_read` | `voice` | Read names and difficult consonant clusters aloud. Mark breaths and emphasis without changing product claims. | The phrasing forces an unnatural breath or changes a brand name. |

## When To Use

Turn the approved brief into scene-safe spoken copy for an avatar presenter. The quality bar is not literary flourish. It is spoken clarity, believable pacing, and one clean point per scene.

## Reference Inputs

- `skills/creative/storytelling.md`

## Process

### 1. Write For Speech, Not For Slides

Prefer:

- short sentences,
- direct verbs,
- one idea per beat,
- explicit transitions,
- conversational emphasis.

If the copy sounds like a brochure when read aloud, rewrite it.

### 2. Break Into Scene-Safe Chunks

Avatar scenes are easier to manage when each section is compact. A useful starting point is:

- hook,
- value statement,
- proof or feature beat,
- CTA.

### 3. Keep On-Screen Text Light

The presenter is already carrying attention. Use on-screen text only for:

- product names,
- short proof points,
- CTA copy,
- legal or compliance text that must appear.

### 4. Use Metadata For Delivery Notes

Recommended metadata keys:

- `scene_copy_map`
- `cta_language`
- `pronunciation_notes`
- `supplied_script_source`
- `legal_text_requirements`

### 5. Quality Gate

- the copy sounds spoken,
- scene lengths are realistic,
- CTA placement is clear,
- text overlays are restrained.

### Mid-Production Fact Verification

Apply `evidence_trace` to uncertain claims, including numbers, dates and attributions.
Use the supplied source or existing research brief first. Preserve quoted speech.
Record the locator in the decision log under `visual_accuracy_check`. Search only
for unresolved gaps when the host authorizes it. Flag or omit unverified additions.

## Common Pitfalls

- Overstuffing one scene because the script reads well on paper.
- Duplicating the same sentence in speech and large text overlays.
- Writing humor or improvisational beats the avatar path cannot sell.

---

## Gate Reminder (Binding)

After independent acceptance, stop at `awaiting_human`. Follow the [per-stage approval rule](../../../PIPELINE_GUIDE.md#per-stage-approval).
