"""Build the original microscopy-inspired glTF assets for the melanoma study."""

import json
import struct
from math import cos, pi, sin
from pathlib import Path

import numpy as np


class Geometry:
    def __init__(self):
        self.points = []
        self.faces = []
        self.count = 0

    def patch(self, points):
        rows, cols, _ = points.shape
        ids = np.arange(rows * cols).reshape(rows, cols) + self.count
        a = ids[:-1]
        b = np.roll(a, -1, 1)
        self.faces.extend(
            [
                np.stack([a, b, a + cols], axis=-1).reshape(-1, 3),
                np.stack([a + cols, b, b + cols], axis=-1).reshape(-1, 3),
            ]
        )
        self.points.append(points.reshape(-1, 3))
        self.count += rows * cols

    def ball(self, center, size, n=12, rough=0, axis=None):
        u, v = np.meshgrid(np.arange(n) * 2 * pi / n, np.linspace(-pi / 2, pi / 2, n // 2 + 1))
        x, y, z = np.cos(u) * np.cos(v), np.sin(u) * np.cos(v), np.sin(v)
        p = np.stack([x, y, z], axis=-1)
        if rough:
            r = (
                np.sin(x * 6 + z * 3) * np.sin(8 * y + 2 * x)
                + 0.54 * np.cos(14 * z + 8 * y) * np.sin(x * 13)
                + 0.26 * np.cos(x * 36 + y * 23) * np.sin(21 * z + 5 * x)
                + 0.14 * np.sin(y * 48 + 14 * z) * np.cos(38 * x)
            )
            p *= 1 + rough * r[:, :, None]
        p = p * size
        if axis is not None:
            w = np.array(axis) / np.linalg.norm(axis)
            a = np.cross(w, [1, 0, 0] if abs(w[0]) < 0.9 else [0, 1, 0])
            a /= np.linalg.norm(a)
            p = p @ np.stack([a, np.cross(w, a), w])
        self.patch(p + center)

    def rod(self, a, b, r, n=12):
        a, b = np.array(a), np.array(b)
        self.ball((a + b) / 2, [r, r, np.linalg.norm(b - a) / 2 + r * 0.6], n, axis=b - a)

    def arrays(self):
        v = np.concatenate(self.points)
        faces = np.concatenate(self.faces)
        tri = v[faces]
        normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        N = np.zeros_like(v)
        for k in range(3):
            np.add.at(N, faces[:, k], normals)
        N /= np.maximum(1e-10, np.linalg.norm(N, axis=1, keepdims=True))
        at_pole = np.linalg.norm(N, axis=1) < 0.1
        N[at_pole] = [0, 0, 1]
        return v, N, faces


class Glb:
    def __init__(self):
        self.bin = bytearray()
        self.doc = {
            "asset": {"version": "2.0", "generator": "OpenMontage"},
            "scene": 0,
            "scenes": [{"nodes": [], "name": "Stage"}],
            "nodes": [],
            "materials": [],
            "meshes": [],
            "accessors": [],
            "bufferViews": [],
        }

    def add(self, key, data):
        items = self.doc.setdefault(key, [])
        items.append(data)
        return len(items) - 1

    def store(self, values, kind, component=5126, extrema=False):
        raw = np.asarray(values, dtype={5126: "<f4", 5125: "<u4", 5123: "<u2"}[component])
        self.bin.extend(bytes(-len(self.bin) % 4))
        view = self.add("bufferViews", {"buffer": 0, "byteOffset": len(self.bin), "byteLength": raw.nbytes})
        self.bin.extend(raw.tobytes())
        record = {"bufferView": view, "type": kind, "componentType": component, "count": len(raw)}
        if extrema:
            record.update(min=np.atleast_1d(raw.min(0)).tolist(), max=np.atleast_1d(raw.max(0)).tolist())
        return self.add("accessors", record)

    def mesh(self, name, geometry, color, glow=0.05, morph=False, skin=False):
        p, n, indices = geometry.arrays()
        rgb = [(int(color[i : i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)]
        mat = self.add(
            "materials",
            {
                "name": name,
                "pbrMetallicRoughness": {
                    "baseColorFactor": rgb + [1.0],
                    "roughnessFactor": 0.52,
                    "metallicFactor": 0.07,
                },
                "emissiveFactor": [c * glow for c in rgb],
            },
        )
        attrs = {"POSITION": self.store(p, "VEC3", extrema=True), "NORMAL": self.store(n, "VEC3")}
        primitive = {
            "attributes": attrs,
            "material": mat,
            "indices": self.store(indices.flatten(), "SCALAR", 5125),
        }
        node = {"name": name, "mesh": self.add("meshes", {"name": name, "primitives": [primitive]})}
        if morph:
            delta = p * np.array([0.115, -0.09, 0.04]) + np.sin(p[:, [1, 2, 0]] * 0.045) * 2.4
            primitive["targets"] = [{"POSITION": self.store(delta, "VEC3", extrema=True)}]
            node["weights"] = [0.0]
        if skin:
            # The two antigen-binding arms share a hinge with the stem at local zero.
            joints = np.zeros((len(p), 4), dtype=int)
            joints[:, 1] = np.where(p[:, 0] < 0, 1, 2)
            weights = np.zeros_like(joints, dtype=float)
            weights[:, 1] = np.clip((-p[:, 1] - 1) / 24, 0, 1)
            weights[:, 0] = 1 - weights[:, 1]
            attrs["JOINTS_0"] = self.store(joints, "VEC4", 5123)
            attrs["WEIGHTS_0"] = self.store(weights, "VEC4")
            node["skin"] = 0
        self.doc["scenes"][0]["nodes"].append(self.add("nodes", node))

    def hinge(self):
        base = self.add("nodes", {"name": "hinge"})
        arms = [self.add("nodes", {"name": name}) for name in ("leftArm", "rightArm")]
        self.doc["nodes"][base]["children"] = arms
        self.doc["scenes"][0]["nodes"].append(base)
        ibm = self.store(np.repeat(np.eye(4)[None, :, :], 3, axis=0), "MAT4")
        self.add("skins", {"joints": [base, *arms], "skeleton": base, "inverseBindMatrices": ibm})
        clock = self.store([0, 0.5, 1], "SCALAR", extrema=True)
        for name, angles in [("float", [0, 10, -3]), ("dock", [-3, -8, 0])]:
            channels = []
            samplers = []
            for i, arm in enumerate(arms):
                values = [a * pi / 360 * (1 if i else -1) for a in angles]
                data = self.store([[0, 0, sin(x), cos(x)] for x in values], "VEC4")
                channels.append({"sampler": i, "target": {"node": arm, "path": "rotation"}})
                samplers.append({"input": clock, "output": data, "interpolation": "LINEAR"})
            self.add("animations", {"name": name, "channels": channels, "samplers": samplers})

    def write(self, path):
        self.bin.extend(bytes(-len(self.bin) % 4))
        self.doc["buffers"] = [{"byteLength": len(self.bin)}]
        raw = json.dumps(self.doc, separators=(",", ":")).encode()
        raw += b" " * (-len(raw) % 4)
        path.write_bytes(
            struct.pack("<4sIIII", b"glTF", 2, len(raw) + len(self.bin) + 28, len(raw), 0x4E4F534A)
            + raw
            + struct.pack("<I4s", len(self.bin), b"BIN\0")
            + self.bin
        )


def build(folder: Path):
    folder.mkdir(exist_ok=True, parents=True)
    rng = np.random.default_rng(14141)
    for name, color, highlight, rough in [
        ("melanoma", "D13B61", "FA7280", 0.118),
        ("lymphocyte", "119EAC", "48EDCF", 0.062),
        ("presenter", "6753C6", "B092FF", 0.085),
    ]:
        glb = Glb()
        shell = Geometry()
        shell.ball([0, 0, 0], 100, 80, rough)
        coat = Geometry()
        beads = Geometry()
        for k in range(640):
            v = rng.normal(size=3)
            v /= np.linalg.norm(v)
            x, y, z = v
            r = 100 * (
                1
                + rough
                * (sin(x * 6 + z * 3) * sin(8 * y + 2 * x) + 0.54 * cos(14 * z + 8 * y) * sin(x * 13))
            )
            if name == "presenter" and k < 42:
                tip = v * rng.uniform(130, 169)
                joint = v * 109 + rng.uniform(-10, 10, 3)
                shell.rod(v * 82, joint, 13)
                shell.rod(joint, tip, 8)
                coat.ball(tip, 6, 8)
            if k < 225:
                size = rng.uniform(3, 7)
                long = rng.uniform(6, 16) if name == "lymphocyte" else size * 1.5
                shell.ball(v * (r - 2), [size, size, long], 8, axis=v)
            else:
                g = beads if k % 4 else coat
                g.ball(v * (r + 2), rng.uniform(1.1, 3.6), 6)
        for part, g, tint in [
            ("membrane", shell, color),
            ("receptors", coat, highlight),
            ("vesicles", beads, color),
        ]:
            glb.mesh(part, g, tint, 0.085, morph=True)
        glb.write(folder / (name + ".glb"))

    glb = Glb()
    stem = Geometry()
    tips = Geometry()
    for side in [-1, 1]:
        stem.rod([side * 6, -3, 0], [side * 7, 58, 0], 10)
        stem.ball([side * 7, 43, 0], [11, 21, 12])
        stem.rod([0, 0, 0], [side * 37, -46, 0], 10)
        stem.rod([side * 20, -12, 0], [side * 48, -45, 0], 7)
        tips.rod([side * 33, -42, 0], [side * 46, -58, 0], 12)
        tips.ball([side * 48, -57, 0], [12, 7, 12])
    glb.mesh("antibody", stem, "F3F1D6", 0.21, skin=True)
    glb.mesh("binding", tips, "FFAD35", 0.35, skin=True)
    glb.hinge()
    glb.write(folder / "antibody.glb")

    for name, colors in [
        ("pd1", ("158BA5", "53F7DF")),
        ("ligand", ("C72F62", "FA7095")),
        ("mhc", ("8263E0", "B2A0FF")),
    ]:
        glb = Glb()
        stalk, cap = Geometry(), Geometry()
        stalk.rod([0, 0, 0], [0, 48, 0], 9)
        if name == "mhc":
            for side in [-1, 1]:
                cap.rod([0, 37, 0], [side * 24, 72, 0], 11)
        else:
            cap.rod([-5, 36, 0], [4, 71, 0], 18, 20)
            for _ in range(48):
                a = rng.uniform(0, 2 * pi)
                cap.ball([16 * cos(a), rng.uniform(40, 69), 16 * sin(a)], rng.uniform(2, 5), 8)
        glb.mesh("stem", stalk, colors[0])
        glb.mesh("head", cap, colors[1], 0.15)
        glb.write(folder / (name + ".glb"))

    for name in ("strand", "peptide"):
        glb = Glb()
        chain = Geometry()
        groups = [Geometry() for _ in range(3)]
        if name == "strand":
            prev = None
            for i in range(98):
                a = i * 0.23
                point = np.array([(i - 49) * 4.9, 32 * sin(a) + 16 * cos(a * 0.34), 31 * cos(a)])
                if prev is not None:
                    chain.rod(prev, point, 4, 8)
                groups[i % 3].rod(point, point + [0, 18 * cos(a), -18 * sin(a)], 3, 8)
                prev = point
            glb.mesh("backbone", chain, "EEAC41", 0.24)
        else:
            for i in range(9):
                groups[i % 3].ball([(i - 4) * 5, sin(i * 1.3) * 5, cos(i * 1.3) * 4], 6.8, 10)
        for index, (g, color) in enumerate(zip(groups, ["FF9228", "FFE37F", "FFD33D"])):
            glb.mesh(f"base{index}", g, color, 0.35)
        glb.write(folder / (name + ".glb"))
