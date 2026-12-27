"""Local revisions of a sealed Auto 1.7 design.

A revision can replay *inputs*. A decision is reusable only for identical
evidence and is always read from an earlier, authenticated review.
"""

from __future__ import annotations

import json
from pathlib import Path

from lib.artwork import _local, read_study
from lib.execution_limits import _journal
from lib.file_digest import fingerprint
from lib.preproduction import PHASES, REVIEWS, review
from lib.production_plan import digest, load_plan

PATCHABLE = {"direction", "sets", "art", "layout", "staging", "choreography", "blocking"}


def _merge(old, changes):
    if isinstance(old, dict) and isinstance(changes, dict):
        return {**old, **{k: _merge(old.get(k), v) for k, v in changes.items()}}
    if isinstance(old, list) and isinstance(changes, dict):
        result = old.copy()
        for k, v in changes.items():
            if not str(k).isdecimal() or int(k) >= len(result) or str(int(k)) != str(k):
                raise ValueError(f"Invalid list position {k}")
            result[int(k)] = _merge(result[int(k)], v)
        return result
    return changes


def baseline(project, revision):
    with _journal(project, readonly=True) as db:
        row = db.execute("SELECT payload FROM events WHERE id=? AND kind='visual'", (revision,)).fetchone()
    if not row:
        raise ValueError("Missing revision baseline")
    history = json.loads(row[0])
    if history[-1]["revision"] != revision:
        raise ValueError("Unexpected revision baseline")
    return {r["phase"]: r for r in history}


def _old(project, entry, rel=None):
    from lib.visual_workflow import _phase_path

    rel = rel or _phase_path(entry["phase"])
    archived = _local(project, f"artifacts/history/{entry['revision']}/{rel}")
    path = archived if archived.is_file() else _local(project, rel)
    if not path.is_file() or fingerprint(path) != entry["files"][rel]:
        raise ValueError(f"Changed revision input {rel}. Resubmit {entry['phase']}")
    if rel.endswith(".mp4"):
        return path.read_bytes()
    text = path.read_text(encoding="utf8")
    return text if rel.endswith(".svg") else json.loads(text)


def _without(data, *omit):
    return {k: v for k, v in data.items() if k not in omit}


def _direction(data, key):
    direction = data["direction"]
    return dict(_without(direction, "treatments"), treatment=direction["treatments"][key])


def compiler_id(runtime):
    from lib.animation_render import runtime_id

    return digest(
        [
            runtime_id(runtime),
            *[
                fingerprint(Path(__file__).with_name(name))
                for name in (
                    "preproduction.py",
                    "design_sheets.py",
                    "revideo_revision.py",
                    "visual_workflow.py",
                )
            ],
        ]
    )


def scene_input(data, key, compiler, previous):
    art = data["art"][key]
    shots = data["layout"][key].get("shots", [])
    linked = (
        data["staging"][key]["carry"]
        or art["match_world"]
        or data["direction"]["treatments"][key]["style"].get("transition")
        or (shots and shots[0].get("transition"))
    )
    return digest(
        [
            compiler,
            _direction(data, key),
            data["scenes"],
            [
                data[p][key]
                for p in ("sets", "art", "events", "layout", "staging", "choreography", "blocking")
            ],
            previous if linked else None,
        ]
    )


def reuse_scene(project, original, key, identity):
    prior = original.get("blocking", {})
    if prior.get("scene_inputs", {}).get(key) != identity:
        return None
    base = f"artifacts/05_layout_staging/{key}/"
    files = {rel: _old(project, prior, rel) for rel in prior["generated"] if rel.startswith(base)}
    compiled = files[base + "scene.json"]
    if any(
        not _local(project, p).is_file() or fingerprint(_local(project, p)) != sha
        for p, sha in compiled.get("media", {}).items()
    ):
        return None
    read_study(project, compiled["blocking"])
    notes = list(prior["local_notes"][key])
    board = dict(
        layout=str(project / "artwork" / compiled["blocking"] / "sheet.png"),
        inspect=notes,
        storyboard=base + "storyboard.svg",
        animatic=base + "animatic.mp4",
        timing=base + "timing.json",
        motion_review=compiled["motion_review"],
        shot_list=compiled["shot_list"],
        reused=True,
    )
    return files, compiled, board


def _dependencies(phase, key, data, files, items):
    direction = _direction(data, key)
    treatment = direction["treatment"]
    style = treatment["style"]
    if phase == "events":
        return {item: [direction, data["events"][key]] for item in items}
    art = data["art"][key]
    if phase == "art":
        common = [
            _without(art, "nodes", "sizes"),
            _without(direction, "treatment"),
            _without(style, "materials", "background", "grain", "ease", "damping", "overshoot", "effects"),
        ]
        # A swatch only affects the objects which actually use it.
        return {
            n: [
                common,
                art["sizes"][n],
                art["nodes"][n],
                files.get(f"artifacts/04_art_design/{key}/models.json", {}).get(
                    (art["nodes"][n].get("model3d") or {}).get("asset")
                ),
                style.get("effects", {}).get(art["nodes"][n]["layer"]),
                data["sets"][key]["objects"][n],
                [style["materials"][p["material"]] for p in art["nodes"][n]["parts"]],
            ]
            for n in items
        }
    base = f"artifacts/05_layout_staging/{key}/"
    if phase == "choreography":
        plan = files[base + "plan.json"]
        shared = [
            _without(plan, "events"),
            _without(style, "materials", "background", "grain", "effects"),
            _without(art, "nodes"),
            {n: _without(node, "parts") for n, node in art["nodes"].items()},
        ]
        # Timing and spatial changes can affect downstream reactions even
        # when those events still have the same move themselves.
        events = plan["events"]
        dependencies = {}
        for name, event in events.items():
            step = event["event"]
            parents = [*step["after"], *([step["during"]] if step["during"] else [])]
            dependencies[name] = digest([event, [dependencies[p] for p in parents]])
        return {n: [shared, dependencies[n]] for n in items}
    scene = files[base + "scene.json"]
    rig = scene["revideo"]
    shots = files[base + "shots.json"]
    common = digest(
        [
            _without(rig, "shots", "actions"),
            scene["events"],
            data["choreography"][key],
            scene["continuity"],
            scene.get("media"),
            scene.get("incoming_scene"),
            data["staging"][key],
            data["sets"][key],
            direction,
        ]
    )
    # A changed camera may also affect its incoming/outgoing cut.
    scope = {str(s["at"]): [common, shots[max(0, i - 1) : i + 2]] for i, s in enumerate(shots)}
    for item in items:
        if item not in scope:
            scope[item] = [
                common,
                shots,
                scene["motion_review"],
                files["artifacts/05_layout_staging/notes.json"][key],
            ]
    return scope


def scope_review(project, entry, original, phase, data, files, items, compiler):
    scopes = {}
    for key, names in items.items():
        dependencies = _dependencies(phase, key, data, files, names)
        scopes[key] = {n: digest([compiler, v]) for n, v in dependencies.items()}
    entry["evidence_inputs"] = scopes
    prior = original.get(phase)
    gate = PHASES[PHASES.index(phase) + 1]
    if not prior or gate not in original or "evidence_inputs" not in prior:
        return
    accepted = review(gate, _old(project, original[gate]), prior)
    retained = {}
    for key, values in scopes.items():
        before = prior["evidence_inputs"].get(key, {})
        same = [n for n, v in values.items() if before.get(n) == v]
        # A removed item changes the scene-level decision.
        if same and not (before.keys() - values.keys()):
            retained[key] = same
    if retained:
        entry["reuse"] = dict(
            source=original[gate]["revision"], reviewed=accepted["revision"], items=retained
        )


def pending(entry):
    keep = entry.get("reuse", {}).get("items", {})
    diff = {k: [n for n in names if n not in keep.get(k, [])] for k, names in entry["review_items"].items()}
    return {k: names for k, names in diff.items() if names}


def complete_review(project, phase, entry, payload, original):
    if "reuse" not in entry:
        return payload
    submitted = review(phase, payload, dict(entry, review_items=pending(entry)))
    old = _old(project, original[phase])
    if (
        old["revision"] != entry["reuse"]["reviewed"]
        or original[phase]["revision"] != entry["reuse"]["source"]
    ):
        raise ValueError("Review source changed")
    for key, names in entry["reuse"]["items"].items():
        accepted = old["scenes"][key]
        if key not in submitted["scenes"]:
            submitted["scenes"][key] = accepted
        else:
            submitted["scenes"][key]["evidence"].update({n: accepted["evidence"][n] for n in names})
    return submitted


def revise(project, phase, payload, *, patch=False):
    from lib.visual_workflow import _advance, _index, _load

    plan = load_plan(project)
    records = _index(project)
    if patch:
        if plan.version != "1.7" or not plan.animation_tool or phase not in PATCHABLE:
            raise ValueError("Use --patch on an Auto 1.7 animation design phase")
        data, _ = _load(project, plan, records)
        if phase not in data or not isinstance(payload, dict):
            raise ValueError("Patch an existing design using a mapping")
        payload = _merge(data[phase], payload)
        if payload == data[phase]:
            raise ValueError("No changes in patch")
        source = records[-1]["revision"]
    else:
        source = records[-1]["baseline"]
    original = baseline(project, source)
    expected = records[-1]["revision"]
    replayed = []
    reused = []
    while True:
        result = _advance(project, phase, payload, source=source, expected=expected, original=original)
        expected = result.pop("_revision")
        if phase == "blocking":
            reused = [key for key, b in result["boards"].items() if b.get("reused")]
        phase = result["next"]
        if phase not in original or PHASES.index(phase) > PHASES.index("motion"):
            break
        if phase in REVIEWS:
            request = result["review"]
            if request["scenes"]:
                break
            payload = dict(revision=request["revision"], scenes={})
        else:
            payload = None if phase == "motion" else _old(project, original[phase])
        replayed.append(phase)
    return dict(result, revision_source=source, replayed=replayed, reused_scenes=reused)
