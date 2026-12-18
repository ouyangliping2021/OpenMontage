# Choose the method by shot

For each important beat decide what must be seen, which original is usable
and what movement conveys meaning. Keep an inexpensive reversible test for
uncertain choices. Use only methods in the approved scope.

| Need | Prefer | What to verify |
| --- | --- | --- |
| Preserve a real product, person or event | Crop, time and caption original material | Fidelity, consent, framing |
| Show data, UI, maps or mathematical motion | Code with Remotion, HTML, Manim or a local renderer | Labels, timing and accuracy |
| Explain supplied photos | Animate layers and annotations in code | The viewer can find the real detail |
| Missing real-world cutaway | Cleared stock if allowed | Source, license, fit |
| A new still composition suffices | Image generation if explicitly enabled | Style and continuity |
| Essential continuous action cannot be achieved otherwise | Video generation if explicitly enabled | Motion, continuity, cost per retry |
| Simple trim, mux, re-encode | FFmpeg or local edit tools | Duration, sync and output streams |

`code_only` excludes generated visuals and stock. Author and render actual
animation code. `code_with_assets` preserves original media in the composition.
For `provided_assets` use only supplied visual content. For `stock_footage`,
`generative` or `hybrid` declare permissions separately. A method never grants
access. TTS, generated sound and music require audio permission.

Check runtime availability without probing disallowed network services. When
online checks are permitted, `video_compose.get_info()["render_engines"]`
reports which engines are installed.
For `video_compose.render`, supply the approved `edit_decisions.render_runtime`.
An Auto or Direct project can inherit it from the frozen plan. For simple
FFmpeg cuts use `source` file paths and in/out seconds. Supply an asset manifest
for asset IDs. Preserve any approved visual family and delivery promise.
Template renders require a `renderer_family`. Encoding, overlays and subtitle
burns process existing files without choosing a composition engine.
A runtime that requires network access is unavailable in offline work.
Rank eligible tools only after deciding the method. A missing tool, failed
render or unused budget is never consent to call an image or video model.
