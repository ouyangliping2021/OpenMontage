"""Compile visual intent against real scene events and the shared projection model."""

import math
from copy import deepcopy
from graphlib import CycleError, TopologicalSorter
from html import escape

from PIL import Image, ImageDraw

from lib.animation_scene import camera_at, framing_notes, sample
from lib.direct_scene import compile_design
from lib.preproduction import check_angles
from lib.visual_workflow import _canvas, _write

from .audit import audit_scene
from .contracts import CameraPlan, Constraints
from .preflight import static_errors


def causal_graph_compile(graph, film, folder):
    by_id = {n.id: n for n in graph.nodes}
    order = {s.id: i for i, s in enumerate(film.scenes)}
    if len(by_id) != len(graph.nodes) or {n.scene for n in graph.nodes} != set(order):
        raise ValueError("Give every scene causal coverage and every node a unique ID")
    if len({(n.scene, n.event) for n in graph.nodes}) != len(by_id):
        raise ValueError("Bind each causal node to a distinct event")
    for node in graph.nodes:
        if set(node.after) - by_id.keys() or len(node.after) != len(set(node.after)):
            raise ValueError(f"{node.id}: invalid causal links")
        if any(order[by_id[p].scene] > order[node.scene] for p in node.after):
            raise ValueError("Cause comes after effect in film order")
    try:
        ids = list(TopologicalSorter({k: n.after for k, n in by_id.items()}).static_order())
    except CycleError as e:
        raise ValueError(f"Causal cycle: {e.args[1]}") from e
    ids.sort(key=lambda k: order[by_id[k].scene])
    lines = []
    ys = {key: i * 82 + 41 for i, key in enumerate(ids)}
    for k in ids:
        y = ys[k]
        node = by_id[k]
        for p in node.after:
            x = max(8, 180 - (y - ys[p]) // 3)
            lines.append(
                f'<path d="M206 {ys[p]} Q{x} {ys[p]} {x} {(ys[p] + y) / 2} T206 {y}" fill="none" stroke="#59CBA8" stroke-width="2" marker-end="url(#tip)"/>'
            )
        label = escape(f"{node.scene} / {node.event} · {node.subject}")
        lines.append(
            f'<rect x="210" y="{y - 33}" rx="8" width="776" height="66" fill="#163345"/>'
            f'<text x="230" y="{y - 6}" fill="#71E3C5">{label}</text>'
            f'<text x="230" y="{y + 17}" fill="white">{escape(node.visible_change[:82])}</text>'
        )
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {len(ids) * 82}" font-family="sans-serif"><defs><marker id="tip" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path fill="#59CBA8" d="M0 0L6 3L0 6Z"/></marker></defs>{"".join(lines)}</svg>'
    _write(folder / "causal_graph.svg", svg, script=True)
    _write(folder / "visual_explanation.json", [by_id[k].model_dump() for k in ids])


def _luma(hex_color):
    rgb = [int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    return sum(
        w * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4)
        for w, v in zip([0.2126, 0.7152, 0.0722], rgb)
    )


def color_board(folder, bible, colors, film):
    if colors.scenes.keys() != {s.id for s in film.scenes}:
        raise ValueError("Color script must cover every scene exactly once")
    palette = {c.lower() for c in bible.palette}
    rows = []
    board = Image.new("RGB", (900, len(colors.scenes) * 86), "#162032")
    draw = ImageDraw.Draw(board)
    for i, s in enumerate(film.scenes):
        grade = colors.scenes[s.id]
        swatches = [grade.background, grade.focus, *grade.fills.values()]
        if {c.lower() for c in swatches} - palette:
            raise ValueError(f"{s.id}: colors outside the style bible")
        a, b = sorted([_luma(c) for c in swatches[:2]])
        ratio = round((b + 0.05) / (a + 0.05), 2)
        rows.append(dict(scene=s.id, ratio=ratio, check_contrast=ratio < 3))
        y = i * 86
        draw.rectangle((0, y, 899, y + 81), grade.background)
        draw.text((12, y + 12), s.id, fill=grade.focus)
        draw.text((12, y + 42), f"{ratio}:1", fill=grade.focus)
        for j, c in enumerate(list(dict.fromkeys(swatches[1:]))[:10]):
            x = 175 + 71 * j
            draw.rectangle((x, y + 10, x + 64, y + 48), c)
            draw.text((x, y + 52), c, fill=grade.focus)
    board.save(folder / "color_script.png")
    _write(folder / "contrast_report.json", rows)


def camera_solver(design, plan, request):
    """A focal length at the initial zoom defines pinhole distance in world units."""
    art = design["art"]
    if "safe_margin" in request.model_fields_set:
        art["margin"] = request.safe_margin
    manual = {s["start"]: s for s in design["layout"].get("shots", [])}
    for view in request.coverage:
        shot = manual.get(view.start)
        if not shot or shot.get("keep"):
            raise ValueError("Coverage needs a manual shot without automatic keep framing")
        if view.observer:
            if view.observer not in art["nodes"]:
                raise ValueError("Unknown POV observer")
            if art.get("depth_range") and not shot.get("eye_offset"):
                raise ValueError("Give a spatial POV shot an eye_offset from its observer")
            shot.update(target=view.observer, center=None, framing="pov", match_cut=False)
        else:
            target = shot.get("target")
            if target not in art["sizes"]:
                raise ValueError("Bind shot size to a target node")
            width, height = art["sizes"][target]
            w, h = _canvas(plan)
            fraction = {"wide": 0.22, "medium": 0.45, "close": 0.78, "extreme-close": 1.25}[view.size]
            shot.update(
                zoom=min(20, fraction * min(w / width, h / height)), framing=view.size, match_cut=False
            )
    starts = set()
    for cut in request.cuts:
        if cut.transition_seconds:
            shot = manual.get(cut.start)
            if not shot or shot.get("transition"):
                raise ValueError("Use a manual graphic cut without a second transition")
            shot["transition"] = dict(
                kind="shape_match",
                source=cut.outgoing,
                target=cut.incoming,
                duration=cut.transition_seconds,
            )
    for lens in request.lenses:
        if lens.start not in manual or lens.start in starts:
            raise ValueError("Bind each lens to one distinct manual shot start beat")
        starts.add(lens.start)
        shot = manual[lens.start]
        shot["distance"] = _canvas(plan)[0] * lens.focal_mm / (lens.sensor_mm * shot.get("zoom", 1))
        shot["purpose"] = lens.motivation


def compile_directed(project, plan, scene, raw, bible, grade, nodes, fps=30, features=()):
    """Apply the same decisions to boards, proofs and the actual master."""
    design = deepcopy(raw)
    request = CameraPlan.model_validate(design.pop("camera_plan", {}))
    constraints = Constraints.model_validate(design.pop("constraints", {}))
    steps = {s["id"]: s for s in design["events"]["steps"]}
    linked = {n["id"]: n["event"] for n in nodes}
    for n in nodes:
        step = steps.get(n["event"])
        if not step or step["subject"] != n["subject"]:
            raise ValueError(f"{n['id']}: causal subject or event does not match design")
        for p in n["after"]:
            if p in linked:
                prev = linked[p]
                if prev not in step.get("after", []) or steps[prev]["start"] >= step["start"]:
                    raise ValueError(f"{step['id']}: missing or mistimed causal predecessor {prev}")
    direction = design["direction"]
    for k in ("shape_language", "lighting", "materials", "palette"):
        direction[k] = bible[k]
    style = direction["treatments"][scene.id]["style"]
    style["background"] = grade["background"]
    for key, color in grade["fills"].items():
        if key not in style["materials"]:
            raise ValueError(f"Unknown material {key} in color script for {scene.id}")
        style["materials"][key]["fill"] = color
    issues = list(static_errors(design, bible["palette"], request.captions))
    if grade["focus"].lower() not in {v["fill"].lower() for v in style["materials"].values()}:
        issues.append("Bind the focus color to a scene material")
    if issues:
        raise ValueError(f"{scene.id}: " + " | ".join(issues[:12]))
    camera_solver(design, plan, request)
    result = compile_design(project, plan, scene, design, captions=request.captions)
    check_angles(result)
    starts = {shot["start"] for shot in result["rig"]["shots"]}
    for cut in request.cuts:
        if cut.start not in starts or cut.incoming not in design["art"]["nodes"]:
            raise ValueError("Bind each cut to a shot start and an incoming node")
        if cut.start and cut.outgoing not in design["art"]["nodes"]:
            raise ValueError(f"Unknown outgoing node {cut.outgoing}")
    result["director_camera"] = request.model_dump()
    result["audit"] = audit_scene(result, constraints, fps)
    for feature in features:
        key = feature["subject"]
        if key not in result["tracks"]:
            raise ValueError(f"{scene.id}: missing visual reference subject {key}")
        if not any(beat["move"].get(key) for beat in result["board"]["beats"]):
            raise ValueError(f"{scene.id}: feature {key} is hidden at every beat")
    result["audit"]["features"] = list(features)
    return result


def framing_proof(scene, folder):
    w, h = scene["board"]["canvas"]
    request = scene["director_camera"]
    lenses = {r["start"]: r for r in request["lenses"]}
    paths = []
    warnings = list(framing_notes(scene))
    for i, (shot, setup) in enumerate(zip(scene["shot_list"], scene["rig"]["shots"], strict=True)):
        lens = lenses.get(setup["start"], {})
        for view in shot["views"]:
            at = view["at"]
            _, _, zoom, _, _, distance, _, _ = camera_at(scene, at)
            beat = next(
                (b for b in reversed(scene["board"]["beats"]) if b["at"] <= at), scene["board"]["beats"][0]
            )
            x, y, bw, bh = sample(scene, at)[beat["focus"]]["box"]
            paths.append(
                dict(
                    **view,
                    shot=i,
                    focus=beat["focus"],
                    screen=[(x + bw / 2) / w, (y + bh / 2) / h],
                    distance=distance,
                    effective_focal_mm=distance * zoom * lens.get("sensor_mm", 36) / w,
                    horizontal_fov=math.degrees(2 * math.atan(w / (2 * zoom * distance))),
                    margin=min(x / w, y / h, 1 - (x + bw) / w, 1 - (y + bh) / h),
                )
            )
    lines = []
    for i, p in enumerate(paths):
        x, y = p["screen"]
        if i % 3:
            prev = paths[i - 1]
            u, v = prev["screen"]
            lines.append(f'<path stroke="#FFBF75" stroke-width="2" d="M{u * w} {v * h}L{x * w} {y * h}"/>')
            d = x - u
            if p["focus"] == prev["focus"] and (
                (d < -0.04 and request["axis"] == "left-to-right")
                or (d > 0.04 and request["axis"] == "right-to-left")
                or (abs(d) > 0.04 and request["axis"] == "locked")
            ):
                warnings.append(f"{p['at']:.2f}s: check screen direction")
        lines.append(
            f'<circle cx="{x * w}" cy="{y * h}" r="4" fill="#7BE7D5"><title>{escape(p["focus"])} {p["at"]:.2f}s</title></circle>'
        )
    _write(
        folder / "camera_paths.svg",
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}"><rect width="{w}" height="{h}" fill="#122331"/>{"".join(lines)}</svg>',
        script=True,
    )
    _write(folder / "camera_paths.json", paths)
    _write(folder / "camera_plan.json", dict(request=request, shots=scene["shot_list"]))
    _write(
        folder / "framing_proof.json",
        dict(warnings=warnings, minimum_margin=min(p["margin"] for p in paths)),
    )
