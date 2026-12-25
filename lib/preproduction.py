"""Contracts for reviewed Revideo design. Planning never starts a browser or encodes media."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from lib.production_plan import Contract, Name, Text
from lib.revideo_scene import Animation, Hex, Movement, Pair, Rig, Shot, Style, Unit
from lib.visual_actions import Action

REVIEWS = {
    "direction_review": "03_direction",
    "art_review": "04_art_design",
    "storyboard_review": "05_layout_staging",
}
PHASES = (
    "scenes",
    "direction",
    "events",
    "direction_review",
    "sets",
    "art",
    "art_review",
    "layout",
    "staging",
    "blocking",
    "storyboard_review",
    "motion",
    "keyframes",
    "inspect",
    "sources",
    "preview",
    "ready",
)
GUIDE = {
    "direction": "Set the film palette and per-scene narrative, executable style and camera policy. "
    "Choose level to forbid pitch, manual for planned shots or auto for event coverage. "
    "Declare required_angles for essential low, level or high views of the subject.",
    "events": "Describe the cause, change, reaction and what a viewer must see at each beat. "
    "Bind event subjects to the objects you will draw. Use emphasis for motivated shot changes.",
    "sets": "Design the environment, subjects, props and supports named in the approved event plan.",
    "art": "Draw every declared object with approved material IDs. Supply its local size and rig. "
    "Use depth and solids where the perspective must change. No camera or movement commands here.",
    "layout": "Place the approved designs at their authored sizes. Use camera from direction and "
    "supply shots here for manual coverage. Keep clear space for action. Match screen position across cuts, "
    "motivate each push and use a fixed frame for small secondary movements.",
    "staging": "Time each focus handoff and visible consequence using the approved actions and narration cues.",
    "blocking": "Block trajectories and action landmarks using moves and actions only. "
    "Check the in, mid and out frames, effective angles, cut displacement and post-contact gaps. "
    "Use relation.after to distinguish a rebound from a lasting connection.",
    "motion": "Compile the reviewed design unchanged. To revise, resubmit the earliest affected design phase.",
}


class Treatment(Contract):
    narrative: Text
    camera: Literal["auto", "level", "manual"]
    style: Style
    required_angles: list[Literal["low", "level", "high"]] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def camera_angles(self):
        if self.camera == "level" and set(self.required_angles) - {"level"}:
            raise ValueError("Level camera cannot supply a low or high angle")
        return self


class Direction(Contract):
    palette: list[Hex] = Field(min_length=2)
    shape_language: Text
    materials: Text
    lighting: Text
    treatments: dict[Name, Treatment]

    @model_validator(mode="after")
    def colors(self):
        palette = {c.lower() for c in self.palette}
        for key, treatment in self.treatments.items():
            style = treatment.style
            colors = [style.background]
            for material in style.materials.values():
                colors.extend([material.fill, material.shade])
                if material.width:
                    colors.append(material.stroke)
            for color in colors:
                if color and color.lower() not in palette:
                    raise ValueError(f"{key}: {color} outside the approved palette")
        return self


class Art(Contract):
    world: Pair
    sizes: dict[Name, Pair]
    nodes: dict[Name, Rig] = Field(min_length=1, max_length=512)
    match_world: list[Name] = Field(default_factory=list)
    cover: Name | None = None
    far: Unit = 0.25
    near: float = Field(default=1.3, ge=1, le=4)
    margin: float = Field(default=0.05, ge=0, lt=0.5)


class Blocking(Contract):
    moves: dict[Name, Movement]
    actions: list[Action] = Field(min_length=2)


Note = Annotated[str, Field(min_length=4, max_length=3000)]


class Decision(Contract):
    accepted: Literal[True]
    evidence: dict[str, Note] = Field(min_length=1)
    decision: Note


class Review(Contract):
    revision: Text
    scenes: dict[Name, Decision]


DRAFTS = {"direction", "events", "sets", "art", "layout", "staging", "blocking"}


def contract(phase):
    from lib.revideo_scene import EventDesign
    from lib.visual_workflow import Layout, Setting, Staging

    class Composition(Layout):
        camera: Literal["auto", "manual", "level"]
        shots: list[Shot] = Field(default_factory=list, max_length=24)

    if phase in REVIEWS:
        return Review
    if phase == "direction":
        return Direction
    models = {
        "events": EventDesign,
        "sets": Setting,
        "art": Art,
        "layout": Composition,
        "staging": Staging,
        "blocking": Blocking,
    }
    return dict[Name, models[phase]]


def exact(actual, expected, label):
    if set(actual) != set(expected):
        raise ValueError(f"{label}: expected exactly {list(expected)}")


def review_request(phase, entry):
    dependencies = {
        "direction_review": ["artifacts/art_direction.json", "artifacts/scene_plan.json"],
        "art_review": ["artifacts/visual/sets.json"],
        "storyboard_review": ["artifacts/visual/layout.json", "artifacts/visual/staging.json"],
    }
    return {
        "revision": entry["revision"],
        "scenes": entry["review_items"],
        "files": dependencies[phase] + sorted(entry["generated"]),
    }


def review(phase, payload, entry):
    check = Review.model_validate(payload)
    if check.revision != entry["revision"]:
        raise ValueError(f"{phase}: stale review, inspect the current revision")
    exact(check.scenes, entry["review_items"], phase)
    for key, decision in check.scenes.items():
        exact(decision.evidence, entry["review_items"][key], f"{phase}/{key} evidence")
        notes = [v.strip() for v in decision.evidence.values()]
        if (
            any(len(note) < 4 for note in notes)
            or len(set(notes)) != len(notes)
            or len(decision.decision.strip()) < 4
        ):
            raise ValueError(f"{key}: supply distinct observations and a decision")
    return check.model_dump()


def review_items(phase, data, results):
    if phase == "events":
        return {k: ["narrative", "art", "camera", "cause"] for k in data["events"]}
    if phase == "art":
        return {k: list(art["nodes"]) for k, art in data["art"].items()}
    if phase == "blocking":
        items = {}
        for key, board in results.items():
            items[key] = [str(shot["at"]) for shot in board["shot_list"]]
            if board["inspect"]:
                items[key].append("inspection_notes")
            for action in board["motion_review"]:
                if "post_contact_gap_px" in action:
                    items[key].append(f"contact:{action['step']}")
        return items


def assemble(data):
    """Motion never owns a second copy of art direction, design or camera intent."""
    motion = {}
    for key, blocking in data["blocking"].items():
        design = {k: v for k, v in data["art"][key].items() if k != "sizes"}
        treatment = data["direction"]["treatments"][key]
        motion[key] = Animation.model_validate(
            dict(**design, **blocking, style=treatment["style"], shots=data["layout"][key]["shots"])
        ).model_dump()
    return motion


def check_angles(scene):
    """Count the effective view in the middle of a shot, including any blend."""
    from lib.revideo_scene import _bounds, sample

    key = scene["scene"]["id"]
    required = scene["direction"]["treatments"][key].get("required_angles", [])
    if not required:
        return
    beats = scene["board"]["beats"]
    covered = set()
    for shot in scene["shot_list"]:
        view = shot["views"][1]
        beat = next((b for b in reversed(beats) if b["at"] <= view["at"]), beats[0])
        focus = beat["focus"]
        if _bounds(sample(scene, view["at"])[focus], scene["board"]["canvas"]) is None:
            continue
        pitch = view["pitch"]
        if abs(pitch) < 5:
            covered.add("level")
        elif scene["revideo"]["nodes"][focus]["depth"] is not None:
            covered.add("high" if pitch > 0 else "low")
    if missing := set(required) - covered:
        raise ValueError(
            f"{key}: missing required angles {sorted(missing)} on the focus. Revise art or shots"
        )


def shot_plan(scene):
    beats = scene["board"]["beats"]
    return [
        dict(
            **summary,
            camera=camera,
            attention=[
                {field: beat[field] for field in ("at", "focus", "action", "cue", "state")}
                for beat in beats
                if camera["at"] <= beat["at"] < camera["until"]
            ],
        )
        for summary, camera in zip(scene["shot_list"], scene["revideo"]["shots"], strict=True)
    ]


def check_design(phase, data, scenes):
    from lib.design_sheets import art_sheet
    from lib.revideo_scene import _order

    files = {}
    if phase == "direction":
        exact(data[phase]["treatments"], scenes, "direction.treatments")
    if phase == "events":
        files["artifacts/03_direction/brief.json"] = {
            k: dict(
                intent=scenes[k]["shot_intent"], treatment=data["direction"]["treatments"][k], events=event
            )
            for k, event in data[phase].items()
        }
    if phase == "sets":
        for key, setting in data[phase].items():
            if any(s["subject"] not in setting["objects"] for s in data["events"][key]["steps"]):
                raise ValueError(f"{key}: every event needs a designed subject")
    if phase == "art":
        for key, art in data[phase].items():
            nodes = art["nodes"]
            exact(nodes, data["sets"][key]["objects"], f"{key} art")
            exact(art["sizes"], nodes, f"{key} sizes")
            angles = data["direction"]["treatments"][key].get("required_angles", [])
            if set(angles) - {"level"} and not any(node["depth"] is not None for node in nodes.values()):
                raise ValueError(f"{key}: required angles need spatial art. Give the focus depth")
            _order(nodes)
            style = data["direction"]["treatments"][key]["style"]
            for name, node in nodes.items():
                if min(art["sizes"][name]) <= 0:
                    raise ValueError(f"{key}/{name}: invalid design size")
                for part in node["parts"]:
                    if part["material"] not in style["materials"]:
                        raise ValueError(f"{key}/{name}: unapproved material")
                    if node["depth"] is not None and part["kind"] not in ("rect", "cylinder"):
                        raise ValueError(f"{name}: spatial art needs solids")
                    if part["kind"] == "cylinder" and node["depth"] is None:
                        raise ValueError(f"{name}: cylinder needs depth")
            files[f"artifacts/04_art_design/{key}.svg"] = art_sheet(art, style)
    if phase == "layout":
        for key, layout in data[phase].items():
            policy = data["direction"]["treatments"][key]["camera"]
            if layout["camera"] != policy or (policy == "manual") != bool(layout["shots"]):
                raise ValueError(f"{key}: follow the approved camera policy, only manual requires shots")
            for name, placement in layout["placements"].items():
                if placement["box"][2:] != data["art"][key]["sizes"][name]:
                    raise ValueError(f"{key}/{name}: revise the artwork before changing size")
    if phase == "staging":
        for key, stage in data[phase].items():
            if any(step["end"] >= len(stage["beats"]) for step in data["events"][key]["steps"]):
                raise ValueError(f"{key}: missing event beat")
    return files
