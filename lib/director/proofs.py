"""Proxies, native style proofs and decoded evidence used at the review gates."""

import math
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageStat

from lib.animation_animatic import _frame
from lib.animation_media import resolve
from lib.animation_render import _paint
from lib.animation_scene import sample
from lib.design_sheets import storyboard
from lib.direct import _audio, _join, _path
from lib.visual_workflow import _read, _write

from .analysis import grid, shot_analyzer
from .audit import camera_audit
from .contracts import Storyboard
from .editing import edit_list
from .planning import framing_proof
from .review import questions
from .story import sequence_checks


def _dimensions(scene):
    w, h = scene["board"]["canvas"]
    scale = min((360 if scene["rig"].get("proxy_geometry") else 480) / max(w, h), 1)
    return max(2, round(w * scale / 2) * 2), max(2, round(h * scale / 2) * 2), scale


def storyboard_render(scene, folder, offset=0):
    folder.mkdir(parents=True, exist_ok=True)
    framing_proof(scene, folder)
    _write(folder / "audit.json", scene["audit"])
    _write(folder / "storyboard.svg", storyboard(scene), script=True)
    w, h, scale = _dimensions(scene)
    key = scene["scene"]["id"]
    tiles = []
    rows = []
    shots = scene["shot_list"]
    for beat in scene["board"]["beats"]:
        t = beat["at"]
        i = max(i for i, s in enumerate(shots) if s["at"] <= t)
        shot = shots[i]
        focus = beat["focus"]
        rows.append(
            dict(
                scene=key,
                at=t,
                film_at=offset + t,
                focus=focus,
                action=beat["action"],
                shot=i,
                renderer=shot["renderer"],
                framing=shot["framing"],
                purpose=shot["purpose"],
                box=sample(scene, t)[focus]["box"],
            )
        )
        tiles.append(
            (_frame(scene, t, w, h, scale), f"{key} · {offset + t:.2f}s · {focus} · {shot['renderer']}")
        )
    grid(tiles, size=(360, 220)).save(folder / "storyboard.png")
    cuts = {item["start"]: item for item in scene["director_camera"]["cuts"]}
    sequence = [
        dict(
            shot,
            start=setup["start"],
            until=setup["until"],
            hold=setup.get("hold", 0),
            zoom_ease=setup.get("zoom_ease", "smooth"),
            cut=cuts.get(setup["start"]),
        )
        for shot, setup in zip(shots, scene["rig"]["shots"], strict=True)
    ]
    _write(folder / "panels.json", dict(panels=rows, shots=sequence))


def board_book(folder, film, measure, brief):
    panels, shots, pages = [], [], []
    edges = []
    offset = 0
    for scene in film.scenes:
        key = scene.id
        out = folder / "scenes" / key
        data = _read(out / "panels.json")
        paths = _read(out / "camera_paths.json")
        for i in range(len(data["shots"])):
            first, last = paths[3 * i], paths[3 * i + 2]
            edges.append([dict(node=v["focus"], center=v["screen"]) for v in (first, last)])
        panels.extend(dict(p, film_at=offset + p["at"]) for p in data["panels"])
        shots.extend(dict(scene=key, film_at=offset + s["at"], **s) for s in data["shots"])
        with Image.open(out / "storyboard.png") as page:
            page.thumbnail((1080, 1600))
            pages.append(page.copy())
        offset += scene.duration
    book = folder / "storyboard"
    reports = {s.id: _read(folder / "scenes" / s.id / "audit.json") for s in film.scenes}
    audit = camera_audit(film, shots, reports)
    audit["warnings"].extend(sequence_checks(film, brief, shots))
    _write(book / "camera_audit.json", audit)
    _write(book / "storyboard.json", Storyboard(panels=panels).model_dump())
    _write(book / "shot_list.json", shots)
    decisions = edit_list(shots, measure, edges)
    _write(book / "edit_list.json", decisions)
    _write(book / "checks.json", questions(audit, decisions))
    pages[0].save(book / "storyboard.pdf", save_all=True, append_images=pages[1:], title="Shot sequence")
    # Keep the wall overview small. Every scene has its own full-size vector sheet.
    overview = (
        pages[0]
        if len(pages) == 1
        else grid([(im, s.id) for im, s in zip(pages, film.scenes)], size=(540, 300))
    )
    overview.save(book / "storyboard.png")


def animatic_render(scene, fps, dest):
    w, h, scale = _dimensions(scene)
    dest.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{w}x{h + 28}",
        "-r",
        str(fps),
        "-i",
        "pipe:0",
        "-c:v",
        "libx264",
        "-threads",
        "1",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        str(dest),
    ]
    with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
        count = round(scene["scene"]["end_seconds"] * fps)
        # Hold sampled images on the film clock, never skip a cut or a beat.
        rate = min(12, fps) if scene["rig"].get("proxy_geometry") else fps
        anchors = {0, count - 1}
        for row in [*scene["board"]["beats"], *scene["rig"]["shots"]]:
            frame = math.ceil(row["at"] * fps - 1e-8)
            anchors.update([frame - 1, frame])
        for i in range(count):
            if i in anchors or i * rate // fps != (i - 1) * rate // fps:
                pixels = _frame(scene, i / fps, w, h, scale).tobytes()
            encoder.stdin.write(pixels)
        encoder.stdin.close()
        if encoder.wait(timeout=90):
            raise ValueError("Could not render animatic")


def animatic_scene(project, plan, film, scene, folder):
    cues = resolve(project, plan, [scene])
    animatic_render(scene, film.fps, folder / "animatic.mp4")
    _write(folder / "cues.json", cues)


def animatic_cut(project, plan, film, folder):
    clips, cues = [], []
    offset = 0
    for scene in film.scenes:
        root = folder / "scenes" / scene.id
        cues.extend(dict(c, at=offset + c["at"]) for c in _read(root / "cues.json"))
        clips.append(root / "animatic.mp4")
        offset += scene.duration
    _join(project, film, _audio(project, plan, film), cues, folder / "animatic/full_film.mp4", parts=clips)


def style_frame_render(project, plan, film, scene, folder):
    resolve(project, plan, [scene])
    key = scene["scene"]["id"]
    out = folder / "art_direction/style_frames" / key
    out.mkdir(parents=True)
    runtime = "threejs" if any(s["renderer"] == "threejs" for s in scene["shot_list"]) else "pixijs"
    rows, tiles = [], []
    with TemporaryDirectory(dir=out) as tmp:
        source = Path(tmp)
        _paint(
            source,
            [scene],
            film.fps,
            "stills",
            None,
            runtime=runtime,
            supersample=film.supersample,
            project=project,
        )
        for i, b in enumerate(scene["board"]["beats"]):
            name = b["focus"]
            stats = _read(source / f"{i}.json")
            for ext in ("png", "mask.png"):
                (source / f"{i}.{ext}").replace(out / f"{i}.{ext}")
            with Image.open(out / f"{i}.png") as img:
                img.thumbnail((480, 320))
                tiles.append((img.copy(), f"{b['at']:.2f}s · {name}"))
            at = b["at"]
            shot = next(s for s in reversed(scene["shot_list"]) if s["at"] <= at)
            rows.append(
                dict(
                    at=at,
                    focus=name,
                    renderer=shot["renderer"],
                    stats=stats,
                    warning=None if stats["visible"] else "Check focus reveal, contrast or occlusion",
                    image=f"{i}.png",
                    mask=f"{i}.mask.png",
                )
            )
    grid(tiles).save(out / "sheet.png")
    _write(out / "visibility.json", rows)


def visual_qa(project, film, key, folder):
    clip = _path(project, key, film.movie)
    result = shot_analyzer(clip)
    record = _read(_path(project, key, "render.json"))
    path = folder / "scenes" / key
    _write(
        path / "quality.json",
        dict(**result, motion_check=record["motion"], shot_renderers=record["shot_renderers"]),
    )
    # Decode actual first/last video frames. The sampled flow timeline can skip the final frame.
    count = round(film.fps * next(s.duration for s in film.scenes if s.id == key))
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(clip),
            "-vf",
            f"select=eq(n\\,0)+eq(n\\,{count - 1}),scale=320:-1",
            "-vsync",
            "0",
            "-threads",
            "1",
            str(path / "edge-%d.png"),
        ],
        check=True,
        timeout=120,
    )
    if not (path / "edge-2.png").exists():
        raise ValueError("Missing last decoded frame")


def continuity(project, plan, film, folder, cues):
    boundaries, summary, tiles = [], [], []
    last = None
    at = 0
    for scene in film.scenes:
        key = scene.id
        report = _read(_path(project, key, "quality.json"))
        paths = _read(_path(project, key, "camera_paths.json"))
        summary.append(
            dict(
                scene=key,
                at=at,
                warnings=report["warnings"],
                audit=_read(_path(project, key, "audit.json"))["warnings"],
                motion=report["motion_check"]["notes"],
                framing=_read(_path(project, key, "framing_proof.json"))["warnings"],
            )
        )
        with (
            Image.open(_path(project, key, "edge-1.png")) as first,
            Image.open(_path(project, key, "edge-2.png")) as end,
        ):
            if last:
                prev, old, exit_point = last
                delta = math.dist(exit_point, paths[0]["screen"])
                color = math.dist(ImageStat.Stat(old).mean, ImageStat.Stat(first).mean)
                boundaries.append(
                    dict(
                        at=at,
                        outgoing=prev,
                        incoming=key,
                        focus_jump=round(delta, 4),
                        rgb_distance=round(color, 2),
                        check=delta > 0.28 or color > 70,
                    )
                )
                tiles.extend([(old, f"{prev} · OUT"), (first.copy(), f"{key} · IN")])
            last = (key, end.copy(), paths[-1]["screen"])
        at += scene.duration
    if tiles:
        grid(tiles, 2).save(folder / "cuts.png")
    book = project / "artifacts/storyboard"
    _write(
        folder / "review/checks.json",
        questions(_read(book / "camera_audit.json"), _read(book / "edit_list.json"), boundaries),
    )
    _write(folder / "continuity_report.json", boundaries)
    _write(folder / "quality_report.json", summary)
    # This is the complete reviewed assembly with its mix. No second renderer pass.
    _join(project, film, _audio(project, plan, film), cues, folder / "review" / film.movie)
    if film.director_profile == "promo":
        from lib.file_digest import fingerprint

        _write(
            folder / "review/first_viewing.json",
            dict(
                clip=film.movie,
                sha256=fingerprint(folder / "review" / film.movie),
                questions=[
                    "What do you recall without cues?",
                    "When did your attention shift?",
                    "What do you want to do next?",
                    "Where, if anywhere, did you get lost?",
                ],
            ),
        )
