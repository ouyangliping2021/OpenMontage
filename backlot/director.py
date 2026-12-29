"""A bounded projection of director proofs for the live board. No raw asset paths."""

import sqlite3

from lib.artwork import _local
from lib.direct import FILM, Film, _identity
from lib.director.feedback import notes
from lib.file_digest import fingerprint
from lib.production_plan import digest, load_plan
from lib.visual_workflow import _read


def snapshot(project):
    def file(name):
        return _local(project, "artifacts/" + name)

    def read(name, default=None):
        try:
            f = file(name + ".json")
            if f.stat().st_size < 4_000_000:
                item = _read(f)
                if isinstance(item, type(default) if default is not None else dict):
                    return item
        except (ValueError, OSError):
            pass
        return default if default is not None else {}

    try:
        film = Film.model_validate(_read(_local(project, FILM)))
        if film.workflow != "director":
            return None
        assets = {}
        plan = load_plan(project)
        # Do not hash entire movies on every SSE update. Only the production
        # command can verify approval. Suppress old previews after a rewrite.
        inputs = [
            file(name)
            for name in (
                "film.json",
                "research/research.json",
                "direction/creative_brief.json",
                "direction/causal_graph.json",
                "art_direction/style_bible.json",
                "art_direction/color_script.json",
            )
        ]
        inputs.extend(file(f"scenes/{scene.id}/design.json") for scene in film.scenes)
        changed = max(p.stat().st_mtime_ns for p in inputs if p.is_file())

        def register(*names):
            for name in names:
                f = file(name)
                if f.is_file():
                    assets[name] = str(f.stat().st_mtime_ns)

        brief = read("direction/creative_brief")
        if brief.get("story"):
            register(
                "direction/narrative_arc.json",
                "direction/emotional_curve.json",
                "direction/visual_motifs.json",
                "direction/scene_connections.json",
            )
        register(
            "research/reference_board.png",
            "research/landmark_features.json",
            "research/reference_analysis.json",
            "research/architecture_study.json",
            "research/geography.json",
            "research/visual_identity.json",
            "direction/causal_graph.svg",
            "art_direction/color_script.png",
        )

        def recent(*names):
            for name in names:
                f = file(name)
                if f.is_file() and f.stat().st_mtime_ns >= changed:
                    register(name)

        recent(
            "storyboard/storyboard.pdf",
            "storyboard/storyboard.png",
            "storyboard/camera_audit.json",
            "storyboard/checks.json",
            "storyboard/edit_list.json",
            "review/checks.json",
            "animatic/full_film.mp4",
            "review/" + film.movie,
            "cuts.png",
            "quality_report.json",
            "continuity_report.json",
            "delivery.json",
        )
        sources = []
        for row in read("research/sources", [])[:12]:
            key = row["id"]
            if not isinstance(key, str) or not key.replace("_", "").replace("-", "").isalnum():
                continue
            prefix = "reference/" + key + "/"
            register(
                *(
                    prefix + n
                    for n in (
                        "contact_sheet.png",
                        "reference_timeline.svg",
                        "motion_paths.svg",
                        "color_analysis.json",
                        "motion_analysis.json",
                        "composition_analysis.json",
                        "shot_analysis.json",
                    )
                )
            )
            sources.append(
                dict(
                    id=key,
                    attribution=row["attribution"],
                    rights=row["rights"],
                    pacing=read(prefix + "pacing"),
                )
            )
        scenes = []
        offset = 0
        for s in film.scenes:
            root = f"scenes/{s.id}/"
            style = f"art_direction/style_frames/{s.id}/"
            design = file(root + "design.json")
            revision = fingerprint(design) if design.is_file() else None
            render = read(root + "render")
            current = style_current = False
            if revision:
                try:
                    current = render.get("input") == _identity(project, plan, film, s, render.get("engine"))
                    style_current = read("director/records/style-" + s.id).get("input") == digest(
                        _identity(project, plan, film, s, None)
                    )
                except (OSError, ValueError, KeyError):
                    pass
            files = [
                "storyboard.svg",
                "storyboard.png",
                "animatic.mp4",
                "camera_paths.svg",
                "camera_paths.json",
                "camera_plan.json",
                "audit.json",
            ]
            recent(*(root + name for name in files))
            if current:
                register(root + film.movie, root + "quality.json", root + "sheet.png")
                if read(root + "comparison").get("after") == revision:
                    register(root + "comparison.png")
            if style_current:
                register(style + "sheet.png", style + "visibility.json")
            frames = []
            visible = read(style + "visibility", []) if style_current else []
            for i, f in enumerate(visible[:24]):
                register(style + f"{i}.png", style + f"{i}.mask.png")
                frames.append(
                    dict(
                        at=f["at"],
                        focus=f["focus"],
                        fraction=f["stats"].get("fraction"),
                        renderer=f["renderer"],
                    )
                )
            quality = read(root + "quality") if current else {}
            scenes.append(
                dict(
                    id=s.id,
                    duration=s.duration,
                    offset=offset,
                    script=s.script,
                    shot=s.shot,
                    renderer=s.renderer,
                    revision=revision,
                    frames=frames,
                    shots=read(root + "camera_plan").get("shots", [])
                    if root + "camera_plan.json" in assets
                    else [],
                    framing=read(root + "framing_proof").get("warnings", [])
                    if root + "camera_plan.json" in assets
                    else [],
                    warnings=quality.get("warnings", [])[:50],
                    review=read("director/reviews/scene/" + s.id) if current else {},
                    comparison=read(root + "comparison"),
                )
            )
            offset += s.duration
        return dict(
            direction=film.direction,
            scenes=scenes,
            movie=film.movie,
            fps=film.fps,
            assets=assets,
            brief=brief,
            checks=read("review/checks", [])[:50] if "review/checks.json" in assets else [],
            sources=sources,
            observations=read("research/observations", []),
            style=read("art_direction/style_bible"),
            colors=read("art_direction/contrast_report", []),
            cuts=read("continuity_report", []) if "continuity_report.json" in assets else [],
            notes=notes(project)[-100:],
        )
    except (sqlite3.Error, OSError, KeyError, ValueError, TypeError, AttributeError, RuntimeError):
        return None
