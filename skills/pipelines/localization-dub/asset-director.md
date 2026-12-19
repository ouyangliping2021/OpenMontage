# Asset Director - Localization Dub Pipeline

## Independent techniques

| Technique | Skill | Method | Reject when |
| --- | --- | --- | --- |
| `locale_audition` | `voice_audition` | Compare one difficult line across authorized voices in the target locale. Listen for emphasis, names and cadence. | The take changes character identity or pronounces a critical term incorrectly. |
| `translation_length` | `dub_alignment` | Fit the meaning and stress of each line into the original interval. Prefer shorter wording to unnatural compression. | A fast reading sacrifices meaning, emphasis or a necessary pause. |
| `script_expansion` | `caption_layout` | Test the longest translated cue with the target font, direction and actual line breaks at delivery size. | Missing glyphs, reordered punctuation or overflow obscures a line. |

## When To Use

This stage produces the localized asset kit: translated subtitle files, dubbed audio, optional lip-sync renders, and any language-specific replacements needed for the final outputs.

## Prerequisites

| Layer | Resource | Purpose |
|-------|----------|---------|
| Schema | `schemas/artifacts/asset_manifest.schema.json` | Artifact validation |
| Prior artifacts | `state.artifacts["scene_plan"]["scene_plan"]`, `state.artifacts["script"]["script"]`, `state.artifacts["idea"]["brief"]` | Language plan and transcript package |
| Tools | `tts_selector`, `subtitle_gen`, `lip_sync`, `audio_enhance` — `tts_selector` auto-discovers all available TTS providers from the registry | Dubbed audio, subtitle, and optional lip-sync production |
| Playbook | Active style playbook | Subtitle and replacement-text rules |

## Process

### 1. Produce Subtitle Assets First

Create the subtitle or caption package for each language. This gives a reviewable fallback even if dubbed-audio generation or lip sync is blocked.

### 1b. Hero Scene Sample (Mandatory)

Before batch asset generation:
1. Identify the hero scene (the visual peak of the video)
2. Generate ONE sample dubbed audio clip for that scene in the target language
3. Present it: "This is the voice direction for the most important scene. Does this match what you're imagining? I'll generate the rest in this style."
4. Wait for approval before proceeding to batch generation

This prevents the most expensive mistake: generating 10+ dubbed assets in a direction the user doesn't like.

### 2. Generate Dubbed Audio Per Language

Use the approved translated script package, not raw machine output. Record which voice or synthesis path was used for each language.

### 3. Treat Lip Sync As Optional

Only generate lip-sync assets for scenes and languages that actually need it. If the tool path is blocked, record that and keep the dub-audio path alive.

### 4. Use Metadata For Localization Truth

Recommended metadata keys:

- `subtitle_assets_by_language`
- `dub_audio_assets_by_language`
- `lip_sync_assets_by_language`
- `voice_map`
- `pronunciation_warnings`
- `blocked_assets`

### 5. Quality Gate

- subtitle assets exist,
- dubbed audio assets exist for planned dub outputs,
- lip-sync remains explicitly optional,
- every referenced file exists.

### Mid-Production Fact Verification

Use supplied references to check how named places, people and objects actually
look in the depicted period. Record a source locator under `visual_accuracy_check`
in the decision log and apply `rights_check` before use. Seek outside references
only for unresolved gaps with host permission. Report uncertainty explicitly.

## Common Pitfalls

- Generating dubbed audio before finalizing translation review.
- Treating lip sync as mandatory for every language.
- Failing to record which language asset maps to which voice and subtitle set.


## When You Do Not Know How

If you encounter a generation technique, provider behavior, or prompting pattern you are unsure about:

1. Check the selected tool's local Layer 3 guidance and API contract.
2. Consult current provider documentation online only for unresolved questions when authorized.
3. **If neither helps**, write a project-scoped skill at `projects/<project-name>/skills/<name>.md` documenting what you learned
4. **Reference source URLs** in the skill so the knowledge is traceable
5. **Log it** in the decision log: `category: "capability_extension"`, `subject: "learned technique: <name>"`

This is especially important for:
- **Video generation prompting** — models respond to specific vocabularies that change with each version
- **Image model parameters** — optimal settings for FLUX, GPT Image, Imagen differ and evolve
- **Audio provider quirks** — voice cloning, music generation, and TTS each have model-specific best practices
- **Remotion component patterns** — new composition techniques emerge as the framework evolves

Identify any unresolved uncertainty before using the technique.

---

## Gate Reminder (Binding)

After independent acceptance, stop at `awaiting_human`. Follow the [per-stage approval rule](../../../PIPELINE_GUIDE.md#per-stage-approval).
