"""Director checks in world units. A layout box may include empty space around a mesh."""

import json
import math
import subprocess
from functools import lru_cache

import numpy as np

from lib.animation_camera import _faces, _local
from lib.animation_render import ENGINE
from lib.animation_scene import world_at


@lru_cache(maxsize=32)
def _vertices(spec):
    # Use the renderer's own Catmull-Rom sampling, caps and lathe resolution.
    script = """
        import {readFileSync} from 'node:fs';
        import {geometry} from './src/geometry.ts';
        const mesh = geometry(JSON.parse(readFileSync(0, 'utf8')));
        const points = mesh.getAttribute("position").array;
        process.stdout.write(Buffer.from(points.buffer, points.byteOffset, points.byteLength));
    """
    run = subprocess.run(
        ["node", "--experimental-strip-types", "--input-type=module", "-e", script],
        input=spec,
        cwd=ENGINE,
        capture_output=True,
        timeout=30,
        check=False,
    )
    if run.returncode:
        raise ValueError("Cannot measure Three.js mesh: " + run.stderr.decode(errors="replace")[-500:])
    points = np.frombuffer(run.stdout, dtype=np.float32).reshape(-1, 3)
    if not len(points) or not np.isfinite(points).all():
        raise ValueError("Invalid Three.js mesh")
    return points * [1, -1, 1]


def _identity(x, y, z):
    return x, y, z


def _points(node):
    if node.get("geometry3d"):
        return _vertices(json.dumps(node["geometry3d"], sort_keys=True).encode())
    return np.asarray(
        [
            point
            for p in node["parts"]
            if p["opacity"] > 0
            for face, _ in _faces(p, _identity)
            for point in face
        ]
    )


def _transform(node, state, points):
    # Reuse the renderer transform (including rigid body quaternions).
    local = _local(state, _identity, state["depth"], node["size"])
    origin = np.array(local(0, 0, 0))
    matrix = np.array([local(*axis) for axis in np.eye(3)]) - origin
    return points @ matrix + origin


def _bounds(points):
    return np.stack([points.min(axis=0), points.max(axis=0)])


def _separation(a, b):
    return float(np.linalg.norm(np.maximum(0, np.maximum(a[0] - b[1], b[0] - a[1]))))


def _gap(spec, points, nodes, states):
    names = spec.subject, spec.support
    boxes = [_bounds(_transform(nodes[n], states[n], points[n])) for n in names]
    distance = _separation(*boxes)
    # With explicit fittings the two anchor points define the joint, even
    # when a tilted object extends above the hinge.
    if spec.kind == "suspended" and spec.anchor is None:
        distance = max(distance, abs(boxes[0][0, 1] - boxes[1][1, 1]))
    if spec.anchor is not None:
        anchors = [
            _transform(nodes[n], states[n], np.asarray(a)) for n, a in zip(names, (spec.anchor, spec.socket))
        ]
        distance = max(
            distance, math.dist(*anchors), *(_separation(box, [p, p]) for box, p in zip(boxes, anchors))
        )
    return float(distance)


def geometry_checks(scene, constraints, fps):
    nodes = scene["rig"]["nodes"]
    beats = scene["board"]["beats"]
    end = scene["scene"]["end_seconds"]
    initial = world_at(scene, 0)
    points = {}
    bounds = {}
    warnings = []
    contacts = []
    for name, node in nodes.items():
        if node.get("depth") is None or node.get("model3d") or node.get("cable"):
            continue
        points[name] = _points(node)
        if not len(points[name]):
            continue
        bounds[name] = _bounds(_transform(node, initial[name], points[name]))

    # A hanging, rotating shape can be detached even when its layout pivot
    # intersects a support. Only infer likely pairs as review questions.
    for name, box in bounds.items():
        node = nodes[name]
        if not node.get("geometry3d") or node["pivot"][1] != 0:
            continue
        pivot = initial[name]
        for support, other in bounds.items():
            if support == name or not other[0, 1] < pivot["y"] <= other[1, 1] + 2:
                continue
            if not other[0, 0] <= pivot["x"] <= other[1, 0]:
                continue
            gap = float(box[0, 1] - other[1, 1])
            if gap > 2:
                warnings.append(
                    {
                        "issue": "possible_detached_support",
                        "at": 0,
                        "node": name,
                        "support": support,
                        "gap": round(gap, 3),
                    }
                )
    for contact in constraints.contacts:
        for name in [contact.subject, contact.support]:
            if name not in bounds:
                raise ValueError(f"{name}: contact checks require visible primitive or procedural solids")
        stop = contact.end
        if contact.start >= len(beats) or (stop is not None and not contact.start <= stop < len(beats)):
            raise ValueError("Contact interval needs ordered beat indices")
        start = beats[contact.start]["at"]
        until = end if stop is None else beats[stop]["at"]
        times = {start, until}
        times.update(b["at"] for b in beats if start <= b["at"] <= until)
        times.update(i / fps for i in range(math.ceil(start * fps), math.ceil(until * fps)))
        gap, at = max((_gap(contact, points, nodes, world_at(scene, t)), t) for t in times)
        if gap > contact.tolerance:
            raise ValueError(
                f"{contact.subject}/{contact.support}: {contact.kind} gap {gap:.3f} at {at:.4f}s"
            )
        contacts.append(
            {
                "subject": contact.subject,
                "support": contact.support,
                "max_gap": round(gap, 4),
                "at": at,
                "samples": len(times),
            }
        )
    return {
        "bounds": {n: box.round(4).tolist() for n, box in bounds.items()},
        "contacts": contacts,
        "warnings": warnings,
    }
