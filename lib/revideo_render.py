"""Offline Revideo driver. Only data crosses into the browser, never project code."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from lib.artwork import _local
from lib.execution_limits import _event, _journal
from lib.export_probe import probe_output
from lib.file_digest import fingerprint
from lib.paths import REPO_ROOT
from lib.production_plan import digest, load_plan
from lib.revideo_evidence import inspection_plan, verify_export
from lib.revideo_scene import sample
from lib.revideo_stream import paint_shots, shots
from lib.visual_workflow import _index, _load, _read, _write, advance, phases, require_render

ENGINE = REPO_ROOT / "revideo-composer"
TIMELINE = "artifacts/visual/timeline.json"


def runtime_id():
    paths = [ENGINE / "package-lock.json", ENGINE / "render.mjs", *sorted((ENGINE / "src").rglob("*.ts"))]
    paths.extend(
        Path(__file__).with_name(name)
        for name in (
            "revideo_media.py",
            "revideo_design.py",
            "revideo_direction.py",
            "revideo_animatic.py",
            "revideo_scene.py",
            "revideo_camera.py",
            "revideo_space.py",
            "revideo_dynamics.py",
            "revideo_render.py",
            "revideo_evidence.py",
            "revideo_stream.py",
            "visual_actions.py",
        )
    )
    return digest([fingerprint(p) for p in paths])


def browser():
    return shutil.which(os.environ.get("CHROMIUM", "chromium")) or shutil.which("google-chrome")


def _binding(project, plan, audio):
    bundle = _read(_local(project, TIMELINE))
    media = sorted({rel for scene in bundle.values() for rel in scene.get("media", {})})
    if audio:
        path = _local(project, audio)
        from lib.material_inventory import check_media_inputs

        check_media_inputs(project, "revideo_compose", {"audio_path": str(path)})
        if (
            not plan.permissions.allow_existing_assets
            or Path(audio).is_absolute()
            or not path.is_relative_to(project.resolve() / "assets")
            or not path.is_file()
            or path.suffix.lower() not in {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg"}
        ):
            raise ValueError("Use a permitted existing local audio mix under assets/")
    elif plan.require_audio and not any(s["events"].get("sounds") for s in bundle.values()):
        raise ValueError("This plan requires --audio assets/MIX")
    return dict(
        runtime="revideo",
        engine=runtime_id(),
        audio=audio,
        **({"media": media} if media else {}),
        timeline=TIMELINE,
        sha256=fingerprint(_local(project, TIMELINE)),
    )


def verify_entry(project, plan, payload):
    entry = _read(_local(project, payload["entry"]))
    if not isinstance(entry, dict) or entry != _binding(project, plan, entry.get("audio")):
        raise ValueError("Stale Revideo binding. Run bind again")
    if not {TIMELINE, entry.get("audio") or TIMELINE, *entry.get("media", [])} <= set(payload["sources"]):
        raise ValueError("Register the Revideo timeline and audio together")
    return entry["audio"]


def still_input(project, plan):
    if plan.runtime != "revideo":
        raise ValueError("Select runtime revideo")
    n = phases(plan).index("keyframes")
    records = _index(project)[:n]
    if len(records) != n:
        raise ValueError(f"Complete {phases(plan)[len(records)]} before rendering stills")
    return _load(project, plan, records)


def _receipt(project, token, mode, paths):
    return digest([token, mode, runtime_id(), [(p, fingerprint(_local(project, p))) for p in paths]])


def verify_receipt(project, token, mode, paths):
    key = _receipt(project, token, mode, paths)
    with _journal(project, readonly=True) as db:
        if not db.execute("SELECT 1 FROM events WHERE id=? AND kind='revideo'", (key,)).fetchone():
            raise ValueError(f"Missing or stale Revideo {mode} render. Render this design again")


def _paint(folder, scenes, fps, mode, audio, *, project=None, profile="h264", supersample=1):
    if profile not in ("h264", "prores422", "prores4444") or supersample not in (1, 2, 3):
        raise ValueError("Invalid output profile or supersampling")
    if mode in ("preview", "stills") and profile != "h264":
        raise ValueError("Use ProRes on master or final")
    chrome = browser()
    if not chrome or not (ENGINE / "node_modules/@revideo/2d").is_dir():
        raise ValueError("Install Chromium and run make install-revideo first")
    duration = scenes[-1]["scene"]["end_seconds"]
    w, h = scenes[0]["board"]["canvas"]
    if w % 2 or h % 2 or w * h > 8294400 or duration * fps > 216000:
        raise ValueError("Use even dimensions up to 4K pixel count and at most 216000 frames")
    if w * h * supersample**2 > 33554432 or max(w, h) * supersample > 16384:
        raise ValueError("Reduce supersampling to stay under 32 megapixels")
    still = mode == "stills"
    scenes = [dict(s, revideo=dict(s["revideo"], supersample=supersample)) for s in scenes]
    movie = "movie.mp4" if profile == "h264" else "movie.mov"
    probes, actions = ({}, []) if still else inspection_plan(scenes, fps)
    jobs = shots(scenes, fps, still, runtime_id(), probes)
    node = ["node", str(ENGINE / "render.mjs"), chrome, "frames.jsonl", "packed"]
    if still:

        def save_still(i, info, png, mask):
            (folder / f"{i}.png").write_bytes(png)
            (folder / f"{i}.mask.png").write_bytes(mask)
            (folder / f"{i}.json").write_text(json.dumps(info["stats"]))

        return dict(cache=paint_shots(folder, node, jobs, fps, still, probes, project, save_still))
    visible = {}
    command = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-f",
        "image2pipe",
        "-framerate",
        str(fps),
        "-i",
        "pipe:0",
    ]
    if audio:
        command += [
            "-protocol_whitelist",
            "file",
            "-i",
            str(audio),
            "-map",
            "0:v",
            "-map",
            "1:a:0",
            "-c:a",
            "aac" if profile == "h264" else "pcm_s24le",
            "-af",
            "apad",
            "-t",
            str(duration),
        ]
    if mode == "preview" and w >= 640:
        command += ["-vf", "scale=ceil(iw/4)*2:ceil(ih/4)*2"]
    if profile != "h264":
        alpha = profile == "prores4444"
        command += [
            "-c:v",
            "prores_ks",
            "-profile:v",
            "4" if alpha else "3",
            "-pix_fmt",
            "yuva444p10le" if alpha else "yuv422p10le",
            "-threads",
            "3",
            movie,
        ]
    else:
        command += [
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-threads",
            "3",
            "-preset",
            "fast",
            "-crf",
            "20" if mode == "preview" else "15",
            "-movflags",
            "+faststart",
            "movie.mp4",
        ]
    with subprocess.Popen(command, cwd=folder, stdin=subprocess.PIPE) as encoder:
        try:

            def encode(i, info, png, mask):
                encoder.stdin.write(png)
                if i in probes:
                    (folder / f"ref-{i}.png").write_bytes(png)
                    visible[i] = info["visibility"]

            cache = paint_shots(folder, node, jobs, fps, still, probes, project, encode)
            encoder.stdin.close()
            if encoder.wait(timeout=120):
                raise ValueError("Revideo encoding failed")
        finally:
            if encoder.poll() is None:
                encoder.kill()
    actual = probe_output(folder / movie)
    if abs(actual["duration_seconds"] - duration) > 0.15 or audio and not actual.get("audio_codec"):
        raise ValueError("Incomplete Revideo export")
    evidence = verify_export(folder, fps, math.ceil(duration * fps - 1e-8), probes, actions, visible)
    return dict(cache=cache, motion_check=evidence)


def render(project, mode, fps, profile="h264", supersample=1):
    plan = load_plan(project)
    if (
        plan.runtime != "revideo"
        or mode not in {"stills", "preview", "master", "final"}
        or not 12 <= fps <= 60
    ):
        raise ValueError("Use Revideo on a directed film at 12–60 fps")
    audio = None
    if mode == "stills":
        data, token = still_input(project, plan)
        scenes = [
            _read(_local(project, f"artifacts/scenes/{s['id']}.json")) for s in data["scenes"]["scenes"]
        ]
    else:
        data, token, _ = require_render(project, plan, preview=mode != "final")
        if mode == "final" and data["preview"]["master"]:
            raise ValueError("Use proof on the exact accepted master")
        audio = verify_entry(project, plan, data["sources"])
        bundle = _read(_local(project, TIMELINE))
        scenes = [bundle[s["id"]] for s in data["scenes"]["scenes"]]
    ident = uuid4().hex
    with TemporaryDirectory(dir=project, prefix=".revideo-") as tmp:
        folder = Path(tmp)
        from lib.revideo_media import resolve, mix

        cues = resolve(project, plan, scenes)
        track = None
        if mode != "stills":
            track = mix(
                folder,
                project,
                _local(project, audio) if audio else None,
                cues,
                scenes[-1]["scene"]["end_seconds"],
            )
        report = _paint(
            folder, scenes, fps, mode, track, project=project, profile=profile, supersample=supersample
        )
        report.update(sound_cues=cues, profile=profile, supersample=supersample)
        if mode == "stills":
            rel = f"artifacts/revideo/{ident}"
            output = _local(project, rel)
            output.parent.mkdir(parents=True, exist_ok=True)
            (folder / "frames.jsonl").unlink()
            studies, stats = {}, []
            for scene in scenes:
                paths = []
                for beat in scene["board"]["beats"]:
                    i = len(stats)
                    item = _read(folder / f"{i}.json")
                    in_transition = any(
                        s.get("transition")
                        and s["at"] <= beat["at"] < s["at"] + s["transition"]["duration"]
                        for s in scene["revideo"]["shots"]
                    )
                    revealing = (
                        not item["visible"] and sample(scene, beat["at"])[beat["focus"]]["reveal"] == 0
                    )
                    if not item["visible"] and not (in_transition or revealing):
                        raise ValueError(f"Focus {beat['focus']} has no visible contrast at {beat['at']}s")
                    stats.append(dict(item, at=beat["at"], mask=f"{rel}/{i}.mask.png"))
                    paths.append(f"{rel}/{i}.png")
                studies[scene["scene"]["id"]] = paths
            folder.rename(output)
            files = [p for paths in studies.values() for p in paths]
            result = dict(keyframes=studies, inspection=stats)
        else:
            suffix = "mp4" if profile == "h264" else "mov"
            rel = f"renders/{mode}-{ident}.{suffix}"
            output = _local(project, rel)
            output.parent.mkdir(parents=True, exist_ok=True)
            (folder / f"movie.{suffix}").rename(output)
            files = [rel]
            result = dict(video=rel, master=mode == "master")
    with _journal(project) as db:
        _event(
            db,
            _receipt(project, token, mode, files),
            "revideo",
            dict(mode=mode, files=files, fps=fps, **report),
        )
    return {**result, **report}


def run_stage(project, mode, *, audio=None, fps=30, profile="h264", supersample=1):
    from lib.production import execute_tool

    plan = load_plan(project)
    if plan.runtime != "revideo":
        raise ValueError("Select runtime revideo")
    if mode == "bind":
        n = phases(plan).index("sources")
        records = _index(project)[:n]
        if len(records) < n:
            raise ValueError("Inspect the actual stills before binding")
        _load(project, plan, records)
        entry = f"artifacts/visual/entry-{uuid4().hex}.json"
        binding = _binding(project, plan, audio)
        _write(_local(project, entry), binding)
        sources = [entry, TIMELINE, *binding.get("media", [])] + ([audio] if audio else [])
        return dict(advance(project, "sources", dict(entry=entry, sources=sources)), entry=entry)
    if audio:
        raise ValueError("Set --audio when binding")
    result = execute_tool(
        project,
        "revideo_compose",
        dict(
            mode=mode,
            fps=fps,
            profile=profile,
            supersample=supersample,
            visual_purpose="preview" if mode in ("preview", "master") else "final",
        ),
    )
    if not result.success:
        raise ValueError(result.error)
    if mode == "stills":
        return {**advance(project, "keyframes", result.data["keyframes"]), **result.data}
    if mode != "final":
        return {
            **advance(project, "preview", {k: result.data[k] for k in ("video", "master")}),
            **result.data,
        }
    return result.data
