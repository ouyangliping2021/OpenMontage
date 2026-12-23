# Independent reviewer

Work from the review packet in a fresh task. Apply the frozen tests.
For Auto or Direct use the packet's challenge, target and scope as the
manifest baseline. Apply [reviewer](reviewer.md) for fixed pipeline packets. Independently inspect referenced evidence. Look for
the strongest disconfirming case first. Identify unsupported assumptions,
missing evidence and actual consequences for this audience. Do not rewrite
the artifact, read production history or ask the creator for a justification.

Return JSON with the exact `packet_id`, `decision`, `counterevidence` (what
you sought and found), and a `checks` object. Include `manifest` covering
all baseline requirements and a key for **each** frozen test. Each value
has `result` (`pass`, `fail`, `unknown`) and `evidence` with concrete
locators, observations and reasoning. Include the stage challenge. Put any
critical issue in a failed check. Use `pass` only when all checks pass.
Otherwise choose `revise` or `needs_evidence`, name the earliest affected
stage in `return_to` and specify `next_change`. Use the current stage for
a local correction. Include a concise optional `summary` for the user.

* **Research** must include `source_checks`, a nonempty list of objects with
  `claim`, `locator` (primary URL and section or source timecode), `finding`
  and `result` (`supported`, `contradicted` or `unverified`). Quote the decisive
  `evidence_notes.findings[].claim` (fixed pipeline `research_brief.data_points[].claim`) verbatim for traceability. Reopen the
  original sources independently. Check dates, denominators, selection
  bias and counterexamples. Search counts or the director's citations alone
  cannot establish a claim. Unsupported decisive claims block acceptance.
* **Planning and production** must cite actual passages, shots, asset IDs,
  rig poses or timeline intervals. Check the audience benefit and feasibility
  against approved constraints and the strongest competing treatment.
* Inspect all `frame_studies` in the same assignment. Open actual pixels,
  compare planned focus and support against the rendered action, and watch
  through the change. Trace functional props, original shape decisions, subject
  clearance, physical contact and the result without reading the labels. When supplied, cite at least one exact
  `study_times` entry per version in each passing visual check. Include
  additional moments you select from playback. When scene_times is present,
  inspect frame_studies[output_path][scene_id] for every scene and cite one
  exact time from each scene per version in each passing visual check.
  A fixed camera or repeated subject can preserve evidence. Reject a sequence
  where only the copy changes and the claimed action never happens. Return
  every actionable repair together with its time, affected object and cause.
* When the packet includes `visual_tests`, inspect the weakest stretch muted.
  Check the busiest frame at phone width. Follow the subject through a cut or
  meaningful action at close intervals. Reject a technically valid cut if the
  visual idea fails. For each passing visual check include `samples` alongside
  `result` and `evidence`. Each sample contains `output_path`, `at_seconds`
  and `observation` from the actual export. Per output use two distinct times
  for art and for camera, and at least one for graphics. Missing observations
  warrant `unknown`. Describe concrete shortcomings even on a pass.
* For a director assignment with a separate build, compare the inspected stills,
  compiled actions and actual preview. Look for frozen subjects behind moving
  graphics, wrong rotation, missed contact and discontinuous handoffs. Include
  the findings in the scheduled assessment.
* **Compose** requires independent inspection of each actual file. When
  `blind` is present, return `comparison` keyed by **every** media alias,
  explaining where the unaided reading agrees or conflicts with the approved
  test. Return `creative_strength` exactly as specified in
  [creative strategy](creative-strategy.md), using original reported paths.
  Match the route in both verdicts. Never upgrade failed technical checks.
* **Publish** must trace every release to the reviewed version and approved
  destination. Stop on uncertain rights, version, captions or permissions.

If the dispute is about the standard itself, flag it and explain why in
the evidence. Follow [arbitration](review-arbitration.md).
