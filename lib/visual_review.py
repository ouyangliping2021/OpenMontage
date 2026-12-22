"""Visual craft checks for authored work. Humans or host agents judge the cut."""

from lib.production_plan import Plan

AUTHORED = frozenset({
    "taste", "visual_system", "cinematography", "images", "video", "code", "world",
    "drawing", "diagram", "motion", "math", "animation", "cutout", "ink", "data",
    "hyperframes", "remotion",
})


def visual_tests(plan: Plan) -> dict:
    """Preserve pre-upgrade packets. New projects serialize the optional field even when null."""
    direction = plan.visual_direction
    if direction is None and not plan.authored and (
        "visual_direction" not in plan.model_fields_set
        or plan.mode != "auto" or plan.level == "lite"
        or not any(AUTHORED.intersection(s.skills) for s in plan.steps)
    ):
        return {}
    tests = {
        "visual_art": {
            "test": direction.art if direction else
                f"Identify a distinctive subject-specific visual idea that serves {plan.intent}",
            "failure": "Generic interchangeable scenery, inconsistent light or scale, or a weak focal subject.",
            "evidence": "Inspect the weakest frame as well as the hero treatment. Describe light, scale and depth.",
        },
        "visual_camera": {
            "test": direction.camera if direction else
                "Show how framing, blocking or a deliberate hold changes what the audience understands.",
            "failure": "Repeated layout or arbitrary moves substitute for development, or cuts lose orientation.",
            "evidence": "Trace attention across a transition or continuous action using two distinct times.",
        },
        "visual_graphics": {
            "test": direction.graphics if direction else
                f"Check hierarchy and legibility for {plan.audience}, including a small-screen view.",
            "failure": "Labels or controls compete with the action, repeat the narration, or hide the point.",
            "evidence": "Inspect the busiest moment at reduced size. For unlabelled footage explain the visual cue.",
        },
    }

    if plan.authored:
        tests["visual_art"]["evidence"] += (
            " Name a subject-specific silhouette, functional prop and support or depth cue in the actual render.")
        tests["visual_camera"]["evidence"] += (
            " Follow cause, contact and result. A persistent subject is valid if its visible state evolves.")
        tests["visual_graphics"]["evidence"] += (
            " Check the critical overlap against the blocking sheet. Explain what survives with text covered.")
        for test in tests.values():
            test["evidence"] += (" Include an exact scene_times sample for every scene in every version."
                                 if plan.visual_process else " Include at least one exact study_times entry per version.")
    return tests


def supported(key: str, samples, outputs: dict, study_times=None) -> bool:
    """Validate coverage and time bounds, never infer beauty from metadata."""
    times = {entry["path"]: set() for entry in outputs.values()}
    if not times or not isinstance(samples, list):
        return False
    durations = {entry["path"]: entry["duration"] for entry in outputs.values()}
    for sample in samples:
        if not isinstance(sample, dict):
            return False
        path, t, text = (sample.get(k) for k in ("output_path", "at_seconds", "observation"))
        if (not isinstance(path, str) or path not in times
                or type(t) not in (int, float) or not 0 <= t < durations[path]
                or not isinstance(text, str) or not text.strip()):
            return False
        times[path].add(t)
    minimum = 2 if key in {"visual_camera", "visual_art"} else 1
    # Allow additional moments of the reviewer's choice. Ground each judgement
    # in at least one of the frames actually decoded for this specific version.
    return all(len(seen) >= minimum and (not study_times or seen.intersection(study_times[path]))
               for path, seen in times.items())
