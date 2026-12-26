"""Shot boundaries, Revideo tracks and a bounded, receipt-checked frame cache."""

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
from lib.revideo_scene import _camera, sample

BUDGET = 512 * 1024**2


def native_tracks(rig):
    """Hand off a whole parent chain only when the native transform is sufficient."""
    nodes = rig["nodes"]
    elbows = {node["arm"]["lower"] for node in nodes.values() if node["arm"]}
    constraints = (
        "pin",
        "arm",
        "look_at",
        "released",
        "sway",
        "limits",
        "dynamic",
        "dynamics",
        "response",
        "attachment",
        "catch",
    )
    tracks = {}
    for name in rig["order"]:
        node = nodes[name]
        if (
            name in elbows
            or node.get("depth") is not None
            or node["ground"] is not None
            or any(node.get(k) for k in constraints)
            or node["parent"]
            and node["parent"] not in tracks
        ):
            continue
        moves = [
            dict(rig["moves"][c["id"]], **{"from": c["from"], "to": c["to"]}) for c in rig["channels"][name]
        ]
        tracks[name] = dict(
            {k: node[k] for k in ("pivot", "size", "angle", "z", "opacity", "parent", "upright")},
            id=name,
            origin=rig["origins"][name],
            moves=moves,
            depth={"near": rig["near"], "far": rig["far"], "middle": 1}[node["layer"]],
        )
    return tracks


def _ceil(at, fps):
    return math.ceil(at * fps - 1e-8)


def shots(scenes, fps, still, engine, probes):
    """Keep absolute frame indices across cuts, including off-grid scene starts."""
    for scene in scenes:
        rig, board = scene["revideo"], scene["board"]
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
            if not frames:
                continue
            prior = rig["shots"][i - 1] if i and shot["blend"] else None
            key = digest([common, shot, prior, frames, [probes.get(round(t * fps)) for t, _ in frames]])
            yield key, scene, shot, frames


def _samples(file, scene, shot, frames, fps, still, probes):
    rig = scene["revideo"]
    style = rig["style"]
    native = native_tracks(rig)
    setup = dict(
        volume=bool(rig.get("depth_range")),
        canvas=scene["board"]["canvas"],
        background=style["background"],
        grain=style["grain"],
        objects={
            k: dict(size=n["size"], parts=n["parts"], spatial=n.get("depth") is not None)
            for k, n in rig["nodes"].items()
        },
        timeline=dict(
            first=frames[0][0],
            last=frames[-1][0],
            fps=fps,
            still=still,
            tracks=list(native.values()),
            **{k: style[k] for k in ("ease", "overshoot", "damping")},
        ),
    )

    def emit(**data):
        print(json.dumps(data, allow_nan=False, separators=(",", ":")), file=file)

    emit(setup=setup)
    independent = (
        len(native) == len(rig["nodes"])
        and not rig.get("cover")
        and not shot["target"]
        and not shot["keep"]
        and not shot["blend"]
    )
    for i, (at, focus) in enumerate(frames):
        inspect = probes.get(round(at * fps), [])
        verify = bool(focus or inspect or i in (0, len(frames) - 1))
        if independent and not verify:
            emit(at=at, camera=_camera(scene, at, {})[:4], poses={})
            continue
        poses, camera = sample(scene, at, with_camera=True)
        expected = {n: poses.pop(n) for n in native}
        emit(
            at=at, poses=poses, camera=camera, focus=focus, probes=inspect, check=expected if verify else None
        )


def _cached(project, key):
    if not project:
        return None
    path = _local(project, f".revideo-cache/{key}.bin")
    if not path.is_file():
        return None
    receipt = digest(["frames", key, fingerprint(path)])
    with _journal(project, readonly=True) as db:
        if db.execute("SELECT 1 FROM events WHERE id=? AND kind='revideo_frames'", (receipt,)).fetchone():
            return path
    return None


def _save(project, key, temp):
    target = _local(project, f".revideo-cache/{key}.bin")
    target.parent.mkdir(exist_ok=True)
    receipt = digest(["frames", key, fingerprint(temp)])
    temp.replace(target)
    with _journal(project) as db:
        _event(db, receipt, "revideo_frames", dict(key=key))


def _prune(project, protected=()):
    if not project:
        return
    folder = _local(project, ".revideo-cache")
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
        raise ValueError("Incomplete Revideo frame stream")
    info = json.loads(header)
    length = info["bytes"] + info["mask"]
    data = source.read(length)
    if len(data) != length:
        raise ValueError("Truncated Revideo frame")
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
            raise ValueError("Unexpected Revideo output or failed render")
        if not still:
            for name, changed in moving.items():
                if not changed:
                    raise ValueError(f"{name}: no intermediate motion within any shot")
    return dict(shots=len(planned), reused=sum(bool(job[-1]) for job in planned), rendered_frames=missing)
