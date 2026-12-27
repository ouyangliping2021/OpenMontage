"""Contracts for reviewed PixiJS design. Planning never starts a browser or encodes media."""

from itertools import pairwise
from typing import Annotated, Literal

from pydantic import Field, model_validator

from lib.production_plan import Contract, Name, Text
from lib.animation_camera import Emphasis
from lib.rigid_body import Physics, turn
from lib.animation_scene import Animation, Hex, Movement, Pair, Rig, Shot, Style, Unit
from lib.visual_actions import Action, Landmark, Relation

REVIEWS = {
    "direction_review": "03_direction",
    "art_review": "04_art_design",
    "choreography_review": "05_layout_staging",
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
    "choreography",
    "choreography_review",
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
    "Declare required_angles for essential low, level or high views of the subject. "
    "Use style.effects per layer for atmospheric blur, color adjustment or WebGL2 bloom. "
    "For PixiJS reflective solids specify material.pbr and style.lighting. "
    "Decide whether shutter, scene transition and grading support the story.",
    "events": "Describe the cause, change, reaction and what a viewer must see at each beat. "
    "Bind event subjects to the objects you will draw. Use emphasis for motivated shot changes. "
    "Plan preparation, contact, follow-through and rest as needed. Grid cues may use fractional beats. "
    "Link approved sound effects to event edges.",
    "sets": "Design the environment, subjects, props and supports named in the approved event plan.",
    "art": "Use depth_range for a shared 3D set with changing occlusion. Put solids in middle, flat art in far/near. "
    "Declare physics and body colliders for simulated collisions. "
    "Draw every declared object with approved material IDs. Supply its local size and rig. "
    "Use depth and solids where the perspective must change. No camera or movement commands here.",
    "layout": "Place the approved designs at their authored sizes. Use camera from direction and "
    "supply shots here for manual coverage. Keep clear space for action. Match screen position across cuts, "
    "motivate each push and use a fixed frame for small secondary movements. "
    "For a focus shift, set shots[].focus_blur per layer to [start_px, end_px]. "
    "Use cut_on to time manual cuts to action marks. Keep the approach and impact readable together.",
    "staging": "Time each focus handoff and visible consequence using the approved actions and narration cues.",
    "choreography": "Before rendering, bind every event ID to a move, spatial reference and visible outcome. "
    "For depth_range, give each process and reaction an expect and a view or event emphasis for auto coverage. "
    "Use relation.after to distinguish a rebound from a lasting connection. Choose per-move easing and window for anticipation, acceleration and holds. "
    "Drive dynamic bodies with impulse. Set impact_with to bind contact to the first collision with a named body. "
    "Avoid uniform spacing across the whole action. Check camera, cause and space together.",
    "blocking": "Submit {} per scene or optional diagnostic marks by action event ID. "
    "Play animatic.mp4 and compare the timing.json spacing, peak and shot coverage with the plan. "
    "Record a time-specific observation in storyboard_review.animatic. Check effective angles, cut displacement and contact gaps.",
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
                if material.gradient:
                    colors.extend(stop.color for stop in material.gradient.stops)
                if material.shadow_color:
                    colors.append(material.shadow_color)
                if material.width:
                    colors.append(material.stroke)
            for color in colors:
                if color and color.lower() not in palette:
                    raise ValueError(f"{key}: {color} outside the approved palette")
        return self


class Art(Contract):
    physics: Physics | None = None
    world: Pair
    depth_range: Pair | None = None
    sizes: dict[Name, Pair]
    nodes: dict[Name, Rig] = Field(min_length=1, max_length=512)
    match_world: list[Name] = Field(default_factory=list)
    cover: Name | None = None
    far: Unit = 0.25
    near: float = Field(default=1.3, ge=1, le=4)
    margin: float = Field(default=0.05, ge=0, lt=0.5)


class LegacyBlocking(Contract):
    moves: dict[Name, Movement]
    actions: list[Action] = Field(min_length=2)


Note = Annotated[str, Field(min_length=4, max_length=3000)]


class Choreography(Contract):
    reference: Name
    read: Note
    move: Movement
    expect: (
        Literal["left", "right", "up", "down", "forward", "back", "turn", "resize", "closer", "farther"]
        | None
    ) = None
    view: Emphasis | None = None
    relation: Relation | None = None


class Blocking(Contract):
    marks: dict[Name, Annotated[list[Landmark], Field(min_length=1, max_length=6)]] = Field(
        default_factory=dict
    )


class Decision(Contract):
    accepted: Literal[True]
    evidence: dict[str, Note] = Field(min_length=1)
    decision: Note


class Review(Contract):
    revision: Text
    scenes: dict[Name, Decision]


DRAFTS = {"direction", "events", "sets", "art", "layout", "staging", "choreography", "blocking"}


def contract(phase):
    from lib.animation_scene import EventDesign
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
        "choreography": dict[Name, Choreography],
        "legacy-blocking": LegacyBlocking,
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
        "choreography_review": [
            "artifacts/visual/events.json",
            "artifacts/visual/layout.json",
            "artifacts/visual/staging.json",
            "artifacts/04_art_design/design.json",
        ],
        "storyboard_review": ["artifacts/visual/layout.json", "artifacts/visual/staging.json"],
    }
    if phase == "storyboard_review":
        dependencies[phase].extend(
            path.removesuffix("coverage.json") + "plan.json"
            for path in entry["generated"]
            if path.endswith("/coverage.json")
        )
    from lib.animation_revision import pending

    return {
        "revision": entry["revision"],
        "scenes": pending(entry),
        **({"retained": entry["reuse"]} if "reuse" in entry else {}),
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
    if phase == "choreography":
        return {key: list(plan) for key, plan in data[phase].items()}
    if phase == "blocking":
        items = {}
        for key, board in results.items():
            items[key] = [str(shot["at"]) for shot in board["shot_list"]]
            if board.get("animatic"):
                items[key].append("animatic")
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
        if "choreography" in data:
            plan = data["choreography"][key]
            marks = blocking["marks"]
            steps = data["events"][key]["steps"]
            required = {
                s["id"] for s in steps if s["phase"] in ("process", "reaction") or plan[s["id"]]["relation"]
            }
            if marks.keys() - required:
                raise ValueError(f"{key}: unexpected blocking marks for {sorted(marks.keys() - required)}")
            actions = []
            for step in steps:
                event = step["id"]
                route = plan[event]
                if event in required:
                    actions.append(
                        dict(
                            subject=step["subject"],
                            start=step["start"],
                            end=step["end"],
                            cause=step["action"],
                            effect=route["read"],
                            relation=route["relation"],
                            landmarks=marks.get(event, []),
                        )
                    )
            blocking = dict(moves={name: entry["move"] for name, entry in plan.items()}, actions=actions)
        motion[key] = Animation.model_validate(
            dict(**design, **blocking, style=treatment["style"], shots=data["layout"][key]["shots"])
        ).model_dump()
    return motion


def check_angles(scene):
    """Count the effective view in the middle of a shot, including any blend."""
    from lib.animation_scene import _bounds, sample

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
        elif scene["rig"]["nodes"][focus]["depth"] is not None:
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
        for summary, camera in zip(scene["shot_list"], scene["rig"]["shots"], strict=True)
    ]


def check_design(phase, data, scenes):
    from lib.design_sheets import art_sheet, space_sheet
    from lib.animation_scene import _order, validate_space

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
            if min(art["world"]) <= 0:
                raise ValueError(f"{key}: expected positive world dimensions")
            exact(nodes, data["sets"][key]["objects"], f"{key} art")
            exact(art["sizes"], nodes, f"{key} sizes")
            angles = data["direction"]["treatments"][key].get("required_angles", [])
            if set(angles) - {"level"} and not any(node["depth"] is not None for node in nodes.values()):
                raise ValueError(f"{key}: required angles need spatial art. Give the focus depth")
            _order(nodes)
            validate_space(key, art)
            style = data["direction"]["treatments"][key]["style"]
            for name, node in nodes.items():
                if min(art["sizes"][name]) <= 0:
                    raise ValueError(f"{key}/{name}: invalid design size")
                for part in node["parts"]:
                    if part["material"] not in style["materials"]:
                        raise ValueError(f"{key}/{name}: unapproved material")
                    if node["depth"] is not None and part["kind"] not in ("rect", "cylinder", "sphere"):
                        raise ValueError(f"{name}: spatial art needs solids")
                    material = style["materials"][part["material"]]
                    if material.get("pbr") and (node["depth"] is None or node["cable"]):
                        raise ValueError(f"{name}: PBR requires a solid with depth")
                    if part["kind"] in ("cylinder", "sphere") and node["depth"] is None:
                        raise ValueError(f"{name}: cylinder or sphere needs depth")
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
    if phase == "choreography":
        for key in scenes:
            base = f"artifacts/05_layout_staging/{key}"
            plan = joint_plan(key, data)
            files[f"{base}/plan.json"] = plan
            if plan["depth_range"]:
                files[f"{base}/space.svg"] = space_sheet(plan)
    return files


def joint_plan(key, data):
    """Join approved inputs by stable IDs before any motion is compiled."""
    art = data["art"][key]
    layout = data["layout"][key]
    beats = data["staging"][key]["beats"]
    steps = data["events"][key]["steps"]
    routes = data["choreography"][key]
    exact(routes, [s["id"] for s in steps], f"{key} choreography")
    objects = {}
    for name, node in art["nodes"].items():
        box = layout["placements"][name]["box"]
        objects[name] = dict(
            box=box,
            pivot=node["pivot"],
            depth=node["depth"],
            layer=node["layer"],
            parent=node["parent"],
            support=data["sets"][key]["objects"][name]["support"],
            body=node.get("body"),
        )
    shots = layout["shots"]
    if shots and (
        shots[0]["start"] != 0
        or any(s["start"] >= len(beats) for s in shots)
        or any(a["start"] >= b["start"] for a, b in pairwise(shots))
    ):
        raise ValueError(f"{key}: ordered shots must start at beat zero and fit staging")
    for shot in shots:
        target = shot["target"]
        if bool(shot["center"]) == bool(target) or (target and target not in objects):
            raise ValueError(f"{key}: choose one camera center or known target")
        if (shot["yaw"] or shot["aim_depth"]) and not art.get("depth_range"):
            raise ValueError(f"{key}: yaw and aim_depth require depth_range")
        if target and shot["aim_depth"]:
            raise ValueError(f"{key}: tracking supplies its own aim_depth")
    events = {}
    for step in steps:
        name, subject = step["id"], step["subject"]
        route = routes[name]
        reference = route["reference"]
        if reference not in objects or reference == subject:
            raise ValueError(f"{key}/{name}: choose another designed object as spatial reference")
        if route["relation"] and route["relation"]["target"] != reference:
            raise ValueError(f"{key}/{name}: contact or separation must use its planned reference")
        if route["view"] and (layout["shots"] or step["emphasis"] not in (None, route["view"])):
            raise ValueError(f"{key}/{name}: view conflicts with approved camera or event emphasis")
        if step["phase"] in ("process", "reaction"):
            if subject not in data["sets"][key]["subjects"] or not any(
                beat["focus"] == subject for beat in beats[step["start"] : step["end"] + 1]
            ):
                raise ValueError(f"{key}/{name}: stage the primary action in focus")
            if art.get("depth_range"):
                if not route["expect"]:
                    raise ValueError(f"{key}/{name}: specify the expected spatial change")
                if objects[subject]["depth"] is None or objects[reference]["depth"] is None:
                    raise ValueError(f"{key}/{name}: use a spatial subject and reference")
                if not (shots or route["view"] or step["emphasis"]):
                    raise ValueError(f"{key}/{name}: specify the camera emphasis before blocking")
        if (route["move"]["depth_delta"] or route["expect"] in ("forward", "back")) and (
            not art.get("depth_range") or objects[subject]["depth"] is None
        ):
            raise ValueError(f"{key}/{name}: depth travel requires a solid and depth_range")
        i, j = step["start"], step["end"]
        views = [
            s
            for index, s in enumerate(shots)
            if s["start"] <= j and (index + 1 == len(shots) or shots[index + 1]["start"] > i)
        ]
        events[name] = dict(
            event=step,
            route=route,
            beats=beats[i : j + 1],
            camera=views
            or dict(
                policy=layout["camera"],
                emphasis=route["view"] or step["emphasis"],
                intent=step["intent"],
                focus=beats[i]["focus"],
            ),
        )
    return dict(
        world=art["world"],
        physics=art.get("physics"),
        depth_range=art.get("depth_range"),
        objects=objects,
        clearances=layout["clearances"],
        continuity=data["staging"][key]["continuity"],
        events=events,
    )


def verify_routes(scene, routes):
    """Compare the solved world motion with each declared relative change."""
    import math

    from lib.animation_scene import camera_at, world_at

    beats = scene["board"]["beats"]

    def xyz(pose):
        return [pose[axis] for axis in ("x", "y", "depth")]

    report = {}
    for step in scene["events"]["steps"]:
        name, subject = step["id"], step["subject"]
        route = routes[name]
        reference = route["reference"]
        start, end = (beats[step[k]]["at"] for k in ("start", "end"))
        samples = []
        for i in range(17):
            at = start + (end - start) * i / 16 if i < 16 else end
            state = world_at(scene, at)

            actor = state[subject]
            camera = camera_at(scene, at)
            samples.append(
                dict(
                    at=at,
                    position=xyz(actor),
                    reference=xyz(state[reference]),
                    angle=actor["angle"],
                    rotation=actor.get("rotation"),
                    size=[actor["sx"], actor["sy"]],
                    aim=[camera[0], camera[1], camera[7]],
                    pitch=camera[4],
                    yaw=camera[6],
                    zoom=camera[2],
                )
            )
        a, b = samples[0], samples[-1]
        initial, final = [[p - q for p, q in zip(s["position"], s["reference"])] for s in (a, b)]
        dx, dy, dz = [q - p for p, q in zip(initial, final)]
        gap = math.hypot(*final) - math.hypot(*initial)
        changes = dict(
            left=-dx,
            right=dx,
            up=-dy,
            down=dy,
            forward=dz,
            back=-dz,
            closer=-gap,
            farther=gap,
            turn=turn(a, b),
            resize=math.dist(a["size"], b["size"]),
        )
        expected = route["expect"]
        if expected and changes[expected] <= 1e-5:
            raise ValueError(f"{name}: expected {expected} relative to {reference}. Revise choreography")
        report[name] = dict(
            subject=subject,
            reference=reference,
            expected=expected,
            change=changes.get(expected),
            samples=samples,
            shots=[s["start"] for s in scene["rig"]["shots"] if s["at"] <= end and s["until"] > start],
        )
    return report
