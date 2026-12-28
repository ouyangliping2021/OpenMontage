"""Opt-in preproduction and evidence for Direct films."""

INPUTS = ("research", "direction", "style", "color", "causality")
SCOPED = ("style-frames", "render", "inspect", "compare")
STEPS = (
    "plan",
    *INPUTS,
    "design",
    "storyboard",
    "animatic",
    "review",
    "style-frames",
    "render",
    "inspect",
    "continuity",
    "finish",
)
SKILLS = {
    "research": ["visual_research", "reference_deconstruction"],
    "direction": ["creative_director"],
    "style": ["art_direction"],
    "color": ["color_script"],
    "causality": ["visual_storytelling"],
    "design": ["storyboard", "director_cinematography"],
    "storyboard": ["storyboard", "director_cinematography"],
    "animatic": ["storyboard"],
    "style-frames": ["art_direction", "director_cinematography"],
    "review": ["visual_review"],
    "inspect": ["visual_review"],
    "continuity": ["visual_review"],
}

# Some tools can run independently. Rendering and writing proof files always
# go through Direct, which owns the project clock, review state and budget.
TOOLS = {
    "visual_reference_board": "research",
    "shot_analyzer": "research",
    "motion_analyzer": "research",
    "composition_analyzer": "research",
    "palette_analyzer": "research",
    "causal_graph_compile": "causality",
    "camera_solver": "storyboard",
    "storyboard_render": "storyboard",
    "animatic_render": "animatic",
    "style_frame_render": "style-frames",
    "visual_qa": "inspect",
    "revision_compare": "compare",
}
