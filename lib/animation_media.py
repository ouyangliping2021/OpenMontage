"""Local media for event cues, envelope animation and colour grading."""

import math
import subprocess
from array import array
from pathlib import Path

from lib.artwork import _local
from lib.file_digest import fingerprint
from lib.material_inventory import check_media_inputs
from lib.pbr import load_maps, textures
from lib.pixi_assets import Model, inventory, load_models, validate_instances
from lib.animation_direction import cue_time

AUDIO = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg"}


def inspect_model(project, plan, asset):
    """Inspect an approved model before a node or choreography has been authored."""
    model = Model(asset=asset).model_dump()
    rig = dict(nodes={"preview": {"model3d": model, "parts": []}}, style={})
    scene = dict(rig=rig, events={})
    files = media_files(project, plan, scene)
    return dict(files=files, model=scene["model_inventory"][asset])


def media_files(project, plan, scene, *, bind=False):
    rig = scene["rig"]
    if plan.runtime != "pixijs" and (
        any(s.get("ssao") or s.get("dof") for s in rig.get("shots", []))
        or any(m.get("gpu_particles") for m in rig.get("moves", {}).values())
        or any(l.get("keys") for l in (rig["style"].get("lighting") or {}).get("lights", []))
        or any(
            (p.get("pbr") or {}).get(k)
            for n in rig["nodes"].values()
            for p in n["parts"]
            for k in ("toon", "shader")
        )
    ):
        raise ValueError("Native 3D effects require the PixiJS runtime")
    assets = {s["asset"]: AUDIO for s in scene["events"].get("sounds", [])}
    assets.update(textures(rig))
    for node in rig["nodes"].values():
        if reactive := node.get("reactive"):
            assets[reactive["asset"]] = AUDIO
    if lut := rig["style"].get("lut"):
        assets[lut] = {".cube"}
    files = {}

    def approve(rel, formats):
        path = _local(project, rel)
        if (
            not plan.permissions.allow_existing_assets
            or Path(rel).is_absolute()
            or not path.is_relative_to(project.resolve() / "assets")
            or not path.is_file()
            or path.suffix.lower() not in formats
        ):
            raise ValueError(f"Use an approved project-relative file in assets/: {rel}")
        check_media_inputs(project, plan.animation_tool, {"asset": str(path)})
        files[rel] = fingerprint(path)
        return path

    for rel, formats in assets.items():
        approve(rel, formats)
    if any(n.get("model3d") for n in rig["nodes"].values()):
        if plan.runtime != "pixijs":
            raise ValueError("glTF scenes require the PixiJS runtime")
        models = load_models(rig, approve)
        catalog = inventory(models)
        validate_instances(rig, catalog)
        if bind:
            rig["models"] = models
        else:
            scene["model_inventory"] = catalog
    return files


def read_cube(path):
    size = None
    colors = []
    if path.stat().st_size > 16 * 1024**2:
        raise ValueError("Use a 3D LUT up to 64 per side")
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        fields = line.split("#", 1)[0].split()
        if not fields or fields[0] == "TITLE":
            continue
        if fields[0] == "LUT_3D_SIZE" and len(fields) == 2:
            size = int(fields[1])
        elif fields[0] in ("DOMAIN_MIN", "DOMAIN_MAX"):
            if list(map(float, fields[1:])) != [float(fields[0] == "DOMAIN_MAX")] * 3:
                raise ValueError("Use normalized 0..1 .cube inputs")
        elif len(fields) == 3:
            colors.extend(map(float, fields))
        else:
            raise ValueError("Expected a normalized 3D .cube file")
    if not size or not 2 <= size <= 64 or len(colors) != 3 * size**3 or not all(map(math.isfinite, colors)):
        raise ValueError("Invalid 3D LUT dimensions or entries")
    return dict(size=size, colors=colors)


def envelope(path, duration, smoothing):
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-protocol_whitelist",
            "file",
            "-i",
            str(path),
            "-t",
            str(duration),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "12000",
            "-f",
            "s16le",
            "-",
        ],
        timeout=90,
    )
    pcm = array("h", raw)
    if not pcm:
        raise ValueError("No samples for reactive animation")
    result = []
    weight = math.exp(-1 / (60 * smoothing)) if smoothing else 0
    level = 0
    for i in range(0, len(pcm), 200):
        samples = pcm[i : i + 200]
        rms = math.sqrt(sum(v * v for v in samples) / len(samples)) / 32768
        level = weight * level + (1 - weight) * rms
        result.append(round(level, 6))
    return result


def resolve(project, plan, scenes):
    cues = []
    duration = scenes[-1]["scene"]["end_seconds"]
    for scene in scenes:
        rig = scene["rig"]
        if media_files(project, plan, scene, bind=True) != scene.get("media", {}):
            raise ValueError("Changed animation assets. Rebuild blocking and review again")
        if maps := load_maps(project, rig):
            rig["textures"] = maps
        if lut := rig["style"].get("lut"):
            rig["lut"] = read_cube(_local(project, lut))
        for node in rig["nodes"].values():
            if react := node.get("reactive"):
                if not 0 <= react["offset"] < duration:
                    raise ValueError("Reactive audio offset outside film")
                react["envelope"] = envelope(
                    _local(project, react["asset"]), duration - react["offset"], react["smoothing"]
                )
        for sound in scene["events"].get("sounds", []):
            at = cue_time(scene["timing"]["events"], sound)
            # A director scene's sound may lead its image. The film join validates absolute time.
            if at >= duration or (at < 0 and "director_camera" not in scene):
                raise ValueError(f"Sound outside film at {at:g}")
            cues.append(dict(at=at, scene=scene["scene"]["id"], **sound))
    return sorted(cues, key=lambda c: c["at"])


def mix(folder, project, audio, cues, duration):
    if not cues:
        return audio
    command = ["ffmpeg", "-nostdin", "-v", "error"]
    tracks = ([(audio, 1, 0)] if audio else []) + [
        (_local(project, c["asset"]), c["gain"], c["at"]) for c in cues
    ]
    filters = []
    for i, (path, gain, at) in enumerate(tracks):
        command.extend(["-protocol_whitelist", "file", "-i", str(path)])
        filters.append(
            f"[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,volume={gain},adelay={round(at * 48000)}S:all=1[a{i}]"
        )
    filters.append(
        "".join(f"[a{i}]" for i in range(len(tracks)))
        + f"amix=inputs={len(tracks)}:normalize=0,alimiter=limit=0.97:latency=1,apad[out]"
    )
    target = folder / "mix.wav"
    subprocess.run(
        command
        + [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "[out]",
            "-t",
            str(duration),
            "-c:a",
            "pcm_s24le",
            str(target),
        ],
        check=True,
        timeout=240,
    )
    return target
