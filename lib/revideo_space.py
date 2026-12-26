"""Visibility of projected convex solids in a shared, right-handed camera space.

Reciprocal eye distance is affine in screen x,y on a plane. Split polygons
crossing a partition before painting back to front, including translucent faces.
"""

from itertools import pairwise


def _plane(vertices):
    x, y, q = vertices[0]
    # The widest triangle in a fan is stable even on a nearly edge-on cap.
    best = 0
    plane = None
    for a, b in pairwise(vertices[1:]):
        dx, dy, dq = a[0] - x, a[1] - y, a[2] - q
        ex, ey, eq = b[0] - x, b[1] - y, b[2] - q
        det = dx * ey - dy * ex
        if abs(det) > best:
            best = abs(det)
            u, v = (dq * ey - dy * eq) / det, (dx * eq - dq * ex) / det
            plane = u, v, q - u * x - v * y
    return plane


def _split(face, plane):
    name, style, vertices, own = face
    a, b, c = plane
    gaps = [q - a * x - b * y - c for x, y, q in vertices]
    sides = [0 if abs(gap) <= 1e-8 else (1 if gap > 0 else -1) for gap in gaps]
    if min(sides) >= 0:
        yield max(sides), face
        return
    if max(sides) <= 0:
        yield min(sides), face
        return
    halves = {-1: [], 1: []}
    for i, vertex in enumerate(vertices):
        if sides[i] * sides[i - 1] < 0 and (own or i):
            t = gaps[i - 1] / (gaps[i - 1] - gaps[i])
            cross = tuple(x + (y - x) * t for x, y in zip(vertices[i - 1], vertex))
            for half in halves.values():
                half.append(cross)
        for side, half in halves.items():
            if sides[i] in (side, 0):
                half.append(vertex)
    for side, half in halves.items():
        yield side, (name, style, half, own)


def _ordered(faces):
    pending = [faces]
    while pending:
        batch = pending.pop()
        if not batch:
            continue
        planes = [f[3] for f in batch if f[3]]
        if not planes:
            yield from sorted(batch, key=lambda f: sum(p[2] for p in f[2]) / len(f[2]))
            continue
        plane = planes[len(planes) // 2]
        groups = {-1: [], 0: [], 1: []}
        for face in batch:
            if face[3] == plane:
                groups[0].append(face)
            else:
                for side, part in _split(face, plane):
                    groups[side].append(part)
        pending.extend((groups[1], [(n, s, v, None) for n, s, v, _ in groups[0]], groups[-1]))


def resolve_visibility(poses, distance):
    faces = []
    for name, pose in sorted(poses.items(), key=lambda item: item[1]["z"]):
        if "paths" not in pose:
            continue
        for path in pose["paths"]:
            points = [(x, y, distance / (distance - z)) for x, y, z in path.pop("vertices")]
            if path["width"]:
                for start, end in pairwise(points):
                    faces.append((name, path, [start, end], None))
            else:
                faces.append((name, path, points, _plane(points)))
        pose["paths"] = []
    for order, (name, style, vertices, _) in enumerate(_ordered(faces)):
        xy = [[round(x, 3), round(y, 3)] for x, y, _ in vertices]
        poses[name]["paths"].append(dict(style, xy=xy, order=order))
