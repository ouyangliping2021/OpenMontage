# Video Reference Analyst — Meta Skill

> Auto. Return a concise reference analysis to the coordinator. For supplied footage use the materials guide. Do not start a pipeline, web search or proposal implicitly.

## When to Use

When the user provides a video URL (YouTube, Shorts, Instagram, TikTok, or any URL)
or a local video file as a REFERENCE — meaning "make me something like this," not
"edit this footage."

When the user wants to edit the supplied footage, use the material intake and
editing skills. Keep reference-only material out of the export.

**Scope.** Analyze the reference and return the requested evidence. Stop after
the analysis when that is the assignment. The remaining sections are techniques
for the coordinator to use only when the brief or a declared step needs them.
Honor the approved method, limits, tools and gates. A reference grants no rights
to download, upload, reuse, generate media or spend money.

## Auto handoff

Use the [reference plan](../../examples/production/reference.yaml) and [reference workflow](../../docs/reference.md). Declare `video_analysis_brief` as an output and an input to the relevant creative steps. Start the step before `python -m lib.production reference ID SOURCE`. Add `--save` for a local analysis-only result. Check the observed keyframes and missing evidence. The handoff includes bounded timing and palette data. Translate these into original scenes, action beats and camera choices.

## Detection Signals

Trigger this skill when:
- User pastes a YouTube/Shorts/Instagram/TikTok URL
- User says "something like this," "inspired by," "in this style," "similar to"
- User uploads a video and says "I want one like this"
- User says "I saw this video and want to make something like it"

Do NOT trigger when:
- User provides footage and says "edit this" or "cut this" → inspect supplied materials and use the editing skill
- User provides audio and says "make a video for this" → plan visuals around the supplied audio
- User just wants a transcript → transcribe locally or use `transcript_fetcher` for an authorized URL

## Protocol

### Analyze the Reference

Use the local reference when available. For a URL, check network permission and
access rights first. Request a local copy if blocked. When authorized, run
VideoAnalyzer with `analysis_depth: "standard"`:

```python
video_analyzer.execute({
    "source": "<url or path>",
    "analysis_depth": "standard",
    "max_keyframes": 20
})
```

Read the resulting VideoAnalysisBrief. Return a compact, evidence-based summary
with timecodes. Retain the five labels for downstream use. State which frames,
audio or transcript you actually inspected and disclose gaps.

```
Reference observations

**Content:** [2-sentence summary of what the video is about]
**Style:** [1 sentence — pacing, visual treatment, energy]
**Structure:** [X scenes over Y seconds, pacing style]
**Motion:** [N of M scenes are motion clips / animated stills / static images.
This video uses [AI-generated video clips / still images with pan-zoom / a mix].]

**5-aspect breakdown (per shot or per shot-group):**
- Subject: [type, count, attributes; subject transitions across shots: revealing / disappearing / switching / complex-alternating; or N/A]
- Subject Motion: [actions in temporal order; interactions; or N/A]
- Scene: [overlays (text/graphics) listed separately; POV (drone/OTS/macro/etc.); setting; time of day; dynamics]
- Spatial Framing: [shot size; subject position; depth; height-relative; how it changes]
- Camera: [playback speed; lens; height; angle; focus/DoF; steadiness; movement]

**What makes it work:** [2-3 specific things — the hook technique, the pacing,
the visual transitions, the narration style]

```

**Motion classification is critical.** Use each shot's `motion_type` and
`flow_variance` to identify visible motion. Verify it against adjacent frames.
Camera motion, subject movement, cuts and overlays need different treatments.
Motion alone cannot identify a model or prove how the original was made.

- `motion_clip` — identify the action and timing to preserve. Consider supplied
  footage, a new recording, code animation, or licensed or generated footage
  when permitted. Check continuity at the decisive beat.
- `animated_still` — check the actual parallax and framing. Controlled motion
  on a supplied image can suffice. Verify text legibility and crop boundaries.
- `static_image` or mixed shots — identify which beats need movement and why.

**Vision analysis:** After presenting the structural data, inspect the extracted
keyframes when you have vision support. Enrich the VideoAnalysisBrief with:
- Per-frame descriptions (subjects, text, composition, color)
- Cross-frame visual continuity and style consistency
- Genre classification and production quality assessment
- Color palette extraction (dominant colors across keyframes)
- Typography style if on-screen text is present
- Transition patterns visible between sequential keyframes

Update the brief's `content_analysis`, `style_profile`, and `replication_guidance`
fields with your visual observations. This is where the analysis becomes truly
comprehensive — the tools provide structure; your vision provides understanding.

### 5-Aspect Structured Output (MANDATORY)

The analyst's report MUST break down the reference video into the **five aspects** from the CMU/Harvard CHAI study (also the canonical structure used in `skills/creative/video-gen-prompting.md`). Keep these labels so later work can reuse the analysis without reparsing prose.

**Decision-tree captioning policy.** For each detected shot, walk all five aspects in order:

> - **Subject:** type, attributes (count, age, role, costume, distinguishing features), multiple-subject disambiguation, transitions across shots (revealing / disappearing / switching / complex-alternating).
> - **Subject Motion:** actions in temporal order; group/interaction patterns (parallel, sequential, reactive); locomotion vs gesture vs facial.
> - **Scene:** **overlays separately** (text, lower thirds, graphics, watermark — call these out as their own layer, do not merge into setting) + POV (drone, aerial, OTS, macro, top-down, dashcam, FPV, handheld, locked-off) + setting + time of day + dynamics (weather, particles, crowd movement).
> - **Spatial Framing:** shot size (ECU/CU/MS/WS/EWS), subject position in frame, depth (foreground/midground/background usage), height-relative (above/at/below subject) — and how each of these **changes** across the shot if the camera or subject moves.
> - **Camera:** playback speed (real-time / slow-mo / time-lapse), lens distortion (anamorphic, fish-eye, tilt-shift), height (ground / eye / overhead), angle (high / low / Dutch), focus / DoF (rack focus, deep focus, shallow), steadiness (locked / handheld / gimbal), movement (push / pull / pan / tilt / dolly / truck / crane / orbit).
>
> **Mark any aspect explicitly as N/A** if it doesn't apply (e.g., "Subject: N/A — pure scenery shot," or "Scene overlays: N/A — no graphics"). **Silent omission is the most common analyst failure** and produces ambiguous downstream prompts.

See `skills/creative/video-gen-prompting.md` for primitive definitions and the canonical vocabulary used at every aspect.

### When planning production

Use the smallest relevant capability check. Inspect the approved assets and
code options first. Look up eligible tools and their requirements selectively.
Avoid probing providers outside the allowed method or network scope.

Map the required effects against verified capabilities. Example for a local project:

```
REFERENCE NEED             AVAILABLE METHOD          CHECK
Camera pushes toward map   Code and supplied map      Inspect label clarity at full zoom
Spoken introduction        Supplied narration        Verify sync and usage rights
Music bed                  No cleared track          Keep silence or request a licensed cue
Action in one shot         Only stills available     Resolve the motion gap before committing
```

**Composition engine selection.** Carry forward any approved runtime. For an
open choice compare eligible engines with the user as described in AGENT_GUIDE.md.
FFmpeg can trim, transcode, burn subtitles or assemble simple cuts. A missing
capability calls for a clear explanation of the gap and permitted alternatives.
Ask before changing the intended motion, budget, method or runtime.

Read install_instructions from the registry for each unavailable tool — do NOT
hardcode key names, provider names, or setup URLs.

### Questions for unresolved creative choices

Use creative intake for material gaps. Check the brief and references first.

1. "Do you want narration in your version, or visuals-only with music?"
2. **If narration: lock the audio architecture now.** Ask:
   "How should the story be told? Options:
   • **Single narrator** — one voice tells the whole story (like a Pixar short)
   • **Character dialogue** — characters speak to each other, no narrator
   • **Narrator + character voices** — narrator drives the story, characters
     have occasional dialogue lines"
   This decision shapes the script, voice casting, and budget. It MUST be
   resolved before committing to dialogue timing, voice casting or cost.
3. "How long should your video be? The reference is [X] seconds."
4. "Is there a specific topic/subject you want, or should I riff on the
   same theme as the reference?"
5. "Any elements from the reference you specifically love or hate?"

Ask only for answers that change the result. Group related questions in one
host questionnaire when available.

### Evidence gaps

Use the declared research policy. With `none`, skip research. With `local_only`,
stay within supplied sources. For an unresolved factual or creative gap, choose
only the relevant checks below. Web search requires explicit permission, an
eligible research policy and an authorized tool. Cite sources and flag any
unresolved claims.

1. **Content landscape:** Compare relevant examples from allowed sources. What works? What's been overdone? What angles are fresh? This grounds
   your proposals in what's actually out there, not just what you imagine.

2. **Style/technique research:** Check available evidence about the
   production approach:
   - If AI video gen: which models handle this subject best? Known prompting
     patterns? Character consistency techniques?
   - If animation: what animation styles suit this content?
   - If the reference has a distinctive technique: how is it achieved?

3. **Subject-matter research:** If the user's topic has factual content (science,
   history, how-things-work), verify the claims that matter to the audience. Even for entertainment/comedy videos, research
   what makes similar content engaging (tropes, hooks, payoff patterns).

**How to present:** Don't dump raw research. Weave findings into your proposals:
- "I looked at similar channels — most food personification videos use X, so our
  twist of Y would stand out"
- "Kling handles anthropomorphic characters well when you use [specific technique]"
- "The top-performing 60-second comedy shorts all use a 3-beat structure: setup,
  escalation, unexpected payoff"

For a lightweight search, cap the pass at 2–3 minutes or the remaining budget,
whichever is smaller. Stop once the gap is resolved.

### Creative options when requested

Compare 2–3 variants for an open direction, or follow the assigned count. An
approved treatment only needs the differentiation and feasibility checks below.

MANDATORY: The agent must NEVER propose a carbon copy. The reference is inspiration,
not a template. Each proposal must have clear creative differentiation.

Use this structure for each variant:

```
## Option [A/B/C]: "[Title]"

**Inspired by:** [what it keeps from the reference — pacing, structure, tone]
**Creative twist:** [what it changes — angle, subject, visual treatment, hook]

**Visual plan:**
- Playbook: [closest match + customizations]
- Visual treatment: [how visuals will be created — which tools, which providers]
- Composition: [approved engine and why it suits the desired motion]
- Motion: [source action / code animation / generated clips if authorized]
- Clip duration strategy: [preserve the rhythm and continuity. For authorized
  generation compare model duration limits, usable seconds and retry cost.
  A continuous 10s shot may save a cut over two 5s calls if the action holds.]

**Audio plan:**
- Audio architecture: [single narrator / character dialogue / narrator + characters]
- Voice casting: [voice name + ID for each role — narrator, character A, etc.]
- Speech: [original audio, recorded voice, silence, or authorized TTS.
  Compare pronunciation, vocal performance, consistency, offline options
  and actual cost before choosing a voice. Verify a representative line.]
- Music: [library track / generated / none]
- Sound design: [any special audio needs]

**Duration:** [X seconds]
**Estimated cost per provider option:**
For a real provider choice, show only eligible options using current quotes:
Provider        Quality    Speed      Cost (N clips)    Total
─────────      ────────   ─────      ──────────────    ─────
[eligible A]   [evidence]  [estimate]  [unit cost]      [total]
[eligible B]   [evidence]  [estimate]  [unit cost]      [total]
+ Image generation: $X.XX (N images × $X.XX each via [provider])
+ TTS narration: $X.XX (N words via [provider])
+ Music: $X.XX ([source])

Honor an existing provider choice. For a material open choice, present eligible
options with costs, recommend one with a brief reason, and let the user decide.

**Honest assessment:** [What this will look like realistically — don't oversell]

**Layer 3 skills:** [List the agent_skills from each tool that will be used.
  These MUST be read before writing any generation prompts. E.g.:
  - Video gen: `ai-video-gen` skill for provider-specific prompt patterns
  - Image gen: `flux-best-practices` for FLUX prompt engineering
  - TTS: `elevenlabs` or `openai-docs` for voice tuning
  Skipping Layer 3 skills is a governance violation.]
```

**Differentiation patterns:**

| Pattern | Example |
|---------|---------|
| **Same structure, different subject** | Reference: "How black holes work" → Ours: "How neutron stars work" with same pacing |
| **Same subject, different angle** | Reference: "Kubernetes explained" → Ours: "Kubernetes from a security engineer's POV" |
| **Same tone, different visual treatment** | Reference: stock footage + voiceover → Ours: animated motion graphics + voiceover |
| **Same content, different platform** | Reference: 10-min YouTube → Ours: 60-sec Shorts version with faster pacing |
| **Counter-take** | Reference: "Why AI will replace jobs" → Ours: "Why AI won't replace YOUR job" |

**Cost transparency is mandatory.** Each concept must include:
- Itemized cost estimate at the user's requested duration
- Cost broken down by: image gen, video gen, TTS, music, total
- Provider names for each cost line
- Honest note about what the budget buys vs. doesn't buy

**Recommendation:** Always recommend one option with a brief reason why. Don't leave
the user paralyzed with equal choices.

### Before authorized generation

**Before ANY asset generation** (sample or full production), the agent MUST:

1. Read the **Layer 2 skill** for each tool from `skills/` directory (usage guidance, input schemas, best practices)
2. Check the `agent_skills` field on every tool that will be used
3. Read each referenced **Layer 3 skill** in `.agents/skills/` (provider-specific prompting)
4. Apply the provider-specific prompting guidance to all generation prompts

**NEVER read tool source code (*.py) to understand how to use a tool.**
Skills exist precisely so the agent doesn't need to read implementation code.
Layer 2 skills describe *what* and *when*. Layer 3 skills describe *how*.

Respect the authorized method. Tool instructions describe technique and do
not grant permission to change providers, upload inputs or generate media.

Example checklist before generating:
```
Tool              agent_skills              Read?
────────────      ────────────────────      ─────
video_selector    ai-video-gen              [ ]
flux_image        flux-best-practices       [ ]
elevenlabs_tts    elevenlabs, text-to-speech [ ]
video_compose     remotion-best-practices   [ ]
```

Read only the chosen tools' guides and apply their technical and quality
instructions within the assignment.

### Representative sample

For an uncertain or high-cost direction, recommend a 10–15 second proof of
the opening hook and one contrasting beat. Estimate cost before committing.
Use the approved method, rights and existing gates. For a short edit, targeted
frames or a short playback may be sufficient. If a sample is required by
the assignment, obtain the scheduled approval before scaling production.

**Sample contents:**
- 1-2 representative scenes (the hook + one middle scene)
- Chosen performance or original audio when applicable
- Representative footage, code-rendered frames or permitted generated visuals
- Music bed and subtitle style when relevant

**Sample checkpoint:**
Present the sample with: "Here's a preview. Does this feel right? Things I can
adjust: voice, visual style, pacing, music, colors."

Version any samples at `projects/<name>/assets/sample/sample_v{N}.mp4`.
Respect revision limits and stop at a required human gate.

### Return to the coordinator

Return the VideoAnalysisBrief, selected timecodes, uncertainties and relevant
differences from the reference. If established, include the chosen treatment,
sample feedback, voice decisions, cost and tool guides consulted. Preserve
creative decisions in the decision log. Resume the current assignment without
adding work or changing modes.

## Multiple Reference Videos

When the user provides multiple references:

1. Analyze each permitted video separately and reuse prior observations when the source is unchanged
2. Present a comparative summary: "Video A does X well, Video B does Y well"
3. Attribute each creative influence to its source
4. Keep one primary VideoAnalysisBrief with concise pointers to secondary evidence

## Error Handling

| Failure | Action |
|---------|--------|
| URL download fails | Report error, suggest: try another URL, provide local file, or proceed without reference |
| No captions available | Use an approved local copy and transcribe locally when allowed |
| Scene detection fails | Fall back to uniform frame sampling |
| All analysis fails | Ask user to describe the reference video verbally, proceed with standard creative intake |

Never silently skip analysis steps. If something fails, tell the user what happened
and what the impact is on the analysis quality.
