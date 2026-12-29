"""Bind reference observations and film-wide story decisions to scene evidence."""

from itertools import pairwise

from lib.visual_workflow import _read, _write


def research_study(folder, research, film):
    scenes = {s.id for s in film.scenes}
    if film.director_profile == "promo" and not research.landmarks:
        raise ValueError(
            "Identify the subject's distinguishing features with sources or labelled assumptions"
        )
    references = {}
    for src in research.sources:
        source = folder / "reference" / src.id
        references[src.id] = {
            key: _read(source / f"{key}.json") for key in ("pacing", "composition_analysis", "color_analysis")
        }
    rows = []
    for feature in research.landmarks:
        if feature.scene not in scenes:
            raise ValueError(f"Unknown research scene {feature.scene}")
        item = feature.model_dump()
        if feature.source:
            ref = references[feature.source]
            duration = ref["pacing"]["duration"]
            if (duration and feature.at >= duration) or (not duration and feature.at != 0):
                raise ValueError(f"{feature.subject}: feature outside reference duration")
            samples = ref["composition_analysis"]
            i = min(range(len(samples)), key=lambda k: abs(samples[k]["at"] - feature.at))
            item.update(measured=samples[i], colors=ref["color_analysis"][i]["colors"])
        rows.append(item)
    dest = folder / "research"
    _write(dest / "landmark_features.json", rows)
    _write(
        dest / "visual_identity.json",
        {
            key: [
                {
                    "subject": r["subject"],
                    "feature": r["feature"],
                    "treatment": r["treatment"],
                    "source": r["source"],
                }
                for r in rows
                if r["scene"] == key
            ]
            for key in sorted(scenes)
        },
    )
    _write(dest / "architecture_study.json", [r for r in rows if r["kind"] == "architecture"])
    _write(dest / "geography.json", [r for r in rows if r["kind"] == "terrain"])
    _write(
        dest / "reference_analysis.json",
        {
            "source_count": len(references),
            "sourced_features": sum(bool(r["source"]) for r in rows),
            "unverified": [
                {"scene": r["scene"], "subject": r["subject"], "assumption": r["assumption"]}
                for r in rows
                if not r["source"]
            ],
            "pacing": {k: v["pacing"] for k, v in references.items()},
        },
    )


def plan_story(folder, brief, film):
    story = brief.story
    if film.director_profile == "promo" and not (brief.author and story):
        raise ValueError("Promo direction requires an author and a complete story")
    if story is None:
        # Replace any previous story exports when the author removes the optional arc.
        for name in ("narrative_arc", "visual_motifs", "scene_connections", "emotional_curve"):
            _write(folder / (name + ".json"), {} if name == "narrative_arc" else [])
        return
    keys = [s.id for s in film.scenes]
    if [b.scene for b in story.beats] != keys:
        raise ValueError("Cover each scene once in film order in story.beats")
    motifs = {m.id: m.appearances for m in story.motifs}
    if len(motifs) != len(story.motifs):
        raise ValueError("Duplicate visual motif")
    for name, appearances in motifs.items():
        if set(appearances) - set(keys) or len(appearances) < min(2, len(keys)):
            raise ValueError(f"{name}: bind a recurring motif to known scene subjects")
    if [(c.outgoing, c.incoming) for c in story.connections] != list(pairwise(keys)):
        raise ValueError("Describe every adjacent scene connection in film order")
    for c in story.connections:
        if c.motif and not {c.outgoing, c.incoming} <= motifs.get(c.motif, {}).keys():
            raise ValueError(f"Bind motif {c.motif} on both sides of the connection")
    content = story.model_dump()
    _write(
        folder / "narrative_arc.json",
        {k: content[k] for k in ("concept", "opening_promise", "payoff", "beats")},
    )
    _write(folder / "visual_motifs.json", content["motifs"])
    _write(folder / "scene_connections.json", content["connections"])
    _write(
        folder / "emotional_curve.json",
        [{"scene": b.scene, "emotion": b.emotion, "intensity": b.intensity} for b in story.beats],
    )


def bindings(research, brief, key):
    features = [item for item in research.get("landmarks", []) if item["scene"] == key]
    for m in (brief.get("story") or {}).get("motifs", []):
        if key in m["appearances"]:
            features.append({"subject": m["appearances"][key], "motif": m["id"], "meaning": m["meaning"]})
    return features


def validate_links(graph, brief):
    story = brief.get("story")
    if not story:
        return
    nodes = {n.id: n for n in graph.nodes}
    for link in story["connections"]:
        a, b = link["outgoing"], link["incoming"]
        if link["kind"] in ("sound", "contrast"):
            continue
        if not any(n.scene == b and any(nodes[p].scene == a for p in n.after) for n in graph.nodes):
            raise ValueError(f"{a} -> {b}: link the incoming causal event to its predecessor")


def sequence_checks(film, brief, shots):
    story = brief.get("story")
    if not story:
        return []
    first = {s["scene"]: s for s in shots if s["at"] == 0}
    notes = []
    for link in story["connections"]:
        kind = link["kind"]
        shot = first[link["incoming"]]
        if (
            kind in ("motion", "graphic", "occlusion", "eyeline")
            and (shot.get("cut") or {}).get("kind") != kind
        ):
            raise ValueError(
                f"{shot['scene']}: declare the planned {kind} handoff in camera_plan.cuts at start 0"
            )
        if kind == "sound":
            notes.append(
                {"issue": "listen_for_sound_bridge", "at": shot["film_at"], "reason": link["reason"]}
            )
    curve = [b["intensity"] for b in story["beats"]]
    if len(film.scenes) > 2 and max(curve) - min(curve) < 0.1:
        notes.append({"issue": "flat_emotional_curve", "at": 0})
    return notes
