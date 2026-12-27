"""Shot boundaries, PixiJS tracks and a bounded, receipt-checked frame cache."""

from __future__ import annotations

from contextlib import ExitStack
import json
import math
from hashlib import sha256
import subprocess
from threading import Timer

from lib.artwork import _local
from lib.execution_limits import _event, _journal
from lib.file_digest import fingerprint
from lib.production_plan import digest
from lib.animation_camera import _faces
from lib.pbr import face_attributes, Lighting
from lib.animation_scene import reference_frame

BUDGET = 512 * 1024**2


def _mesh(node):
    """Build immutable local faces once. Projection and clipping follow the native camera."""
    if node.get("depth") is None:
        return []
    if node.get("cable"):
        part = node["parts"][0]
        return [dict(vertices=[], light=1, fill=part["fill"], alpha=part["opacity"])]
    mesh = []
    for part in node["parts"]:
        faces = list(_faces(part, lambda x, y, z: (x, y, z)))
        for index, (vertices, light) in enumerate(faces):
            face = dict(vertices=vertices, light=round(light, 3), fill=part["fill"], alpha=part["opacity"])
            if surface := part.get("pbr"):
                face.update(pbr=surface, **face_attributes(part, index, vertices, len(faces) - 2))
            mesh.append(face)
    return mesh


def native_tracks(rig):
    """Preserve the compiler's topological order and solved boundary conditions."""
    tracks = {}
    for name in rig["order"]:
        node = rig["nodes"][name]
        moves = [
            dict(rig["moves"][c["id"]], **{"from": c["from"], "to": c["to"]}) for c in rig["channels"][name]
        ]
        tracks[name] = dict(
            {k: v for k, v in node.items() if k not in {"parts", "depth"} and v is not None},
            id=name,
            origin=rig["origins"][name],
            moves=moves,
            depth={"near": rig["near"], "far": rig["far"], "middle": 1}[node["layer"]],
            worldDepth=node.get("depth"),
            mesh=_mesh(node),
        )
    return tracks


def _ceil(at, fps):
    return math.ceil(at * fps - 1e-8)


def shots(scenes, fps, still, engine, probes):
    """Keep absolute frame indices across cuts, including off-grid scene starts."""
    outgoing = None
    for scene in scenes:
        rig, board = scene["rig"], scene["board"]
        start, end = (scene["scene"][k] for k in ("start_seconds", "end_seconds"))
        if _ceil(end, fps) <= _ceil(start, fps):
            raise ValueError("No frame in a scene. Increase fps")
        # Material values are baked into parts. Notes, marks and unused swatches
        # cannot change pixels. Include the preceding camera for blended cuts.
        base = {k: v for k, v in rig.items() if k not in ("actions", "shots", "style")}
        base["style"] = {k: v for k, v in rig["style"].items() if k != "materials"}
        common = digest([engine, start, end, board["canvas"], base, fps, still])
        for i, shot in enumerate(rig["shots"]):
            last = i + 1 == len(rig["shots"])
            stop = end if last else rig["shots"][i + 1]["at"]
            if still:
                frames = [
                    (b["at"], b["focus"])
                    for b in board["beats"]
                    if shot["at"] <= b["at"] and (last or b["at"] < stop)
                ]
            else:
                frames = [(n / fps, None) for n in range(_ceil(shot["at"], fps), _ceil(stop, fps))]
            previous = outgoing if shot.get("transition") else None
            outgoing = (scene, shot, common)
            if not frames:
                continue
            prior = rig["shots"][i - 1] if i and shot["blend"] else None
            key = digest([common, shot, prior, frames, [probes.get(round(t * fps)) for t, _ in frames]])
            if previous:
                old_scene, old_shot, old_common = previous
                key = digest([key, old_common, old_scene["rig"]["shots"]])
                yield key, dict(scene, outgoing=(old_scene, old_shot)), shot, frames
            else:
                yield key, scene, shot, frames


def _setup(scene, shot, frames, fps, still):
    rig = scene["rig"]
    style = rig["style"]
    native = native_tracks(rig)
    index = rig["shots"].index(shot)
    setup = dict(
        vignette=style.get("vignette", 0),
        lut=rig.get("lut"),
        transparent=style.get("transparent", False),
        supersample=rig.get("supersample", 1),
        shutter=shot.get("shutter") or style.get("shutter"),
        effects=style.get("effects", {}),
        volume=bool(rig.get("depth_range")),
        canvas=scene["board"]["canvas"],
        background=style["background"],
        grain=style["grain"],
        objects={
            k: dict(
                size=n["size"],
                parts=n["parts"] if n.get("depth") is None else [],
                layer=n["layer"],
                spatial=n.get("depth") is not None,
            )
            for k, n in rig["nodes"].items()
        },
        timeline=dict(
            start=scene["scene"]["start_seconds"],
            end=scene["scene"]["end_seconds"],
            shot=shot,
            previous=rig["shots"][index - 1] if index and shot["blend"] else None,
            depthRange=rig.get("depth_range"),
            margin=rig["margin"],
            cover=rig.get("cover"),
            locks=rig.get("locks", []),
            first=frames[0][0],
            last=frames[-1][0],
            fps=fps,
            still=still,
            tracks=list(native.values()),
            **{k: style[k] for k in ("ease", "overshoot", "damping")},
        ),
    )

    if rig.get("models"):
        setup["models"] = rig["models"]
    if rig.get("models") or any(face.get("pbr") for track in native.values() for face in track["mesh"]):
        setup["lighting"] = style.get("lighting") or Lighting().model_dump()
        setup["textures"] = rig.get("textures", {})
    return setup


def _samples(file, scene, shot, frames, fps, still, probes):
    setup = _setup(scene, shot, frames, fps, still)
    if outgoing := scene.get("outgoing"):
        old, prior = outgoing
        last = math.nextafter(prior["until"], -math.inf)
        setup["previous"] = _setup(old, prior, [(last, None)], fps, True)

    def emit(**data):
        print(json.dumps(data, allow_nan=False, separators=(",", ":")), file=file)

    emit(setup=setup)
    for i, (at, focus) in enumerate(frames):
        inspect = probes.get(round(at * fps), [])
        frame = dict(at=at, poses={}, focus=focus, probes=inspect, check=None)
        if focus or inspect or i in (0, len(frames) - 1):
            # Independent reference samples guard the handoff, never drive playback.
            poses, camera, world = reference_frame(scene, at)
            frame["check"] = {
                name: {k: v for k, v in pose.items() if k in ("box", "angle", "opacity", "reveal", "quad")}
                for name, pose in poses.items()
            }
            frame["cameraCheck"] = camera
            frame["worldCheck"] = world
        emit(**frame)


def _cached(project, key):
    if not project:
        return None
    path = _local(project, f".animation-cache/{key}.bin")
    if not path.is_file():
        return None
    receipt = digest(["frames", key, fingerprint(path)])
    with _journal(project, readonly=True) as db:
        if db.execute("SELECT 1 FROM events WHERE id=? AND kind='animation_frames'", (receipt,)).fetchone():
            return path
    return None


def _save(project, key, temp):
    target = _local(project, f".animation-cache/{key}.bin")
    target.parent.mkdir(exist_ok=True)
    receipt = digest(["frames", key, fingerprint(temp)])
    temp.replace(target)
    with _journal(project) as db:
        _event(db, receipt, "animation_frames", dict(key=key))


def _prune(project, protected=()):
    if not project:
        return
    folder = _local(project, ".animation-cache")
    # Keep scheduled hits until they have been read. Evict older data as each
    # shot is published rather than accumulating an entire feature on disk.
    total = 0
    paths = sorted(folder.glob("*.bin"), key=lambda p: (p in protected, p.stat().st_mtime_ns), reverse=True)
    for path in paths:
        if len(path.stem) != 64 or not all(c in "0123456789abcdef" for c in path.stem):
            continue
        total += path.stat().st_size
        if total > BUDGET and path not in protected:
            total -= path.stat().st_size
            path.unlink(missing_ok=True)


def _read_frame(source, cache):
    header = source.readline(65536)
    if not header.endswith(b"\n"):
        raise ValueError("Incomplete animation frame stream")
    info = json.loads(header)
    length = info["bytes"] + info["mask"]
    data = source.read(length)
    if len(data) != length:
        raise ValueError("Truncated animation frame")
    if cache and cache.tell() <= BUDGET:
        cache.write(header)
        cache.write(data)
    return info, data[: info["bytes"]], data[info["bytes"] :]


def paint_shots(folder, node, jobs, fps, still, probes, project, consume):
    planned = [(key, scene, shot, frames, _cached(project, key)) for key, scene, shot, frames in jobs]
    missing = 0
    script = folder / "frames.jsonl"
    with script.open("w", encoding="utf8") as file:
        for _, scene, shot, frames, hit in planned:
            if not hit:
                _samples(file, scene, shot, frames, fps, still, probes)
                missing += len(frames)
    with ExitStack() as stack:
        if missing:
            process = stack.enter_context(subprocess.Popen(node, cwd=folder, stdout=subprocess.PIPE))
            timer = Timer(120 + (10 if still else 2) * missing, process.kill)
            timer.start()
            stack.callback(timer.cancel)
            stack.callback(lambda: process.kill() if process.poll() is None else None)
        index = 0
        moving = {}
        future = {job[-1] for job in planned if job[-1]}
        for key, scene, _, frames, hit in planned:
            name = scene["scene"]["id"]
            moving.setdefault(name, False)
            distinct = set()
            future.discard(hit)
            temp = folder / "shot.bin"
            with ExitStack() as files:
                source = files.enter_context(hit.open("rb")) if hit else process.stdout
                cache = files.enter_context(temp.open("wb")) if project and not hit else None
                for _ in frames:
                    info, png, mask = _read_frame(source, cache)
                    if not still and not moving[name]:
                        distinct.add(sha256(png).digest())
                        moving[name] = len(distinct) >= 3
                    consume(index, info, png, mask)
                    index += 1
            if cache:
                if temp.stat().st_size <= BUDGET:
                    _save(project, key, temp)
                    _prune(project, future)
                else:
                    temp.unlink()
        if missing and (process.stdout.read(1) or process.wait()):
            raise ValueError("Unexpected animation output or failed render")
        if not still:
            for name, changed in moving.items():
                if not changed:
                    raise ValueError(f"{name}: no intermediate motion within any shot")
    return dict(shots=len(planned), reused=sum(bool(job[-1]) for job in planned), rendered_frames=missing)
