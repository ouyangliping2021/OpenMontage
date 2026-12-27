"""Local glTF 2.0 assets and seekable PixiJS 3D performance contracts."""

from __future__ import annotations

import ast
import base64
import io
import json
import math
import re
import struct
from itertools import chain, pairwise
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import unquote, urlsplit

from PIL import Image
from pydantic import Field, model_validator

from lib.production_plan import Contract, Name, Text, digest
from lib.animation_design import Cue, Hex, Unit

XYZ = Annotated[list[float], Field(min_length=3, max_length=3)]
Positive = Annotated[float, Field(gt=0)]


class Shader(Contract):
    """Restricted GLSL expressions, with local xyz, time in seconds and one animated control."""

    color: str = "rgb"
    displacement: str = "0.0"
    start: float = 0
    end: float = 1

    @model_validator(mode="after")
    def expressions(self):
        functions = {
            "vec2",
            "vec3",
            "sin",
            "cos",
            "abs",
            "pow",
            "min",
            "max",
            "mix",
            "fract",
            "length",
            "normalize",
            "smoothstep",
            "step",
            "clamp",
            "dot",
            "floor",
            "mod",
            "sqrt",
            "exp",
        }
        for fragment, expression in enumerate((self.displacement, self.color)):
            # Parse a common GLSL/Python arithmetic subset. No directives, declarations,
            # statements or user-defined functions can enter the generated shader.
            if not re.fullmatch(r"[A-Za-z0-9 +*/.,()\-]{1,512}", expression) or any(
                token in expression for token in ("/*", "//", "++", "--")
            ):
                raise ValueError("Expected a GLSL arithmetic expression")
            try:
                tree = ast.parse(expression.strip(), mode="eval")
            except SyntaxError as exc:
                raise ValueError("Invalid shader expression") from exc
            allowed = {"p", "t", "u"} | ({"rgb"} if fragment else set())
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id in allowed | functions:
                    continue
                if isinstance(node, ast.Attribute) and re.fullmatch(r"[xyz]{1,3}|[rgb]{1,3}", node.attr):
                    continue
                if (
                    isinstance(node, ast.Constant)
                    and type(node.value) in (float, int)
                    and abs(node.value) < 1e38
                ):
                    continue
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in functions
                ):
                    continue
                if isinstance(
                    node,
                    (
                        ast.Expression,
                        ast.Load,
                        ast.UnaryOp,
                        ast.BinOp,
                        ast.Add,
                        ast.Sub,
                        ast.Mult,
                        ast.Div,
                        ast.USub,
                        ast.UAdd,
                    ),
                ):
                    continue
                raise ValueError("Use a local GLSL arithmetic expression with p, rgb, t and u")
        return self


class Toon(Contract):
    bands: int = Field(default=4, ge=2, le=16)
    specular_size: Unit = 0.18
    rim_power: Positive = 3
    rim_intensity: float = Field(default=0.4, ge=0, le=5)


class Dof(Contract):
    quality: Literal["auto", "low", "high"] = "low"
    focus: Name | Positive
    end_focus: Name | Positive | None = None
    range: float = Field(default=50, ge=0)
    falloff: Positive = 200
    blur: float = Field(default=8, gt=0, le=32)


class Occlusion(Contract):
    radius: Positive = 28
    intensity: float = Field(default=1, gt=0, le=8)
    bias: float = Field(default=0.4, ge=0)
    samples: int = Field(default=12, ge=4, le=32)
    resolution: float = Field(default=0.5, ge=0.25, le=1)


class LightKey(Contract):
    at: float = 0
    event: Name | None = None
    edge: Literal["start", "end", "contact", "peak_speed", "settle", "release", "peak"] = "start"
    position: XYZ | None = None
    target: XYZ | None = None
    intensity: float | None = Field(default=None, ge=0)
    color: Hex | None = None


class PoseKey(Contract):
    at: float = Field(ge=0)
    value: list[float] = Field(min_length=1, max_length=64)


class Channel(Contract):
    node: Text
    bone: bool = False
    property: Literal["position", "rotation", "scale", "weights"]
    keys: list[PoseKey] = Field(min_length=1, max_length=2048)
    ease: Literal["linear", "smooth", "step"] = "smooth"

    @model_validator(mode="after")
    def validate_keys(self):
        if self.bone and self.property == "weights":
            raise ValueError("Morph weights need a mesh node")
        size = len(self.keys[0].value) if self.property == "weights" else 3
        if any(len(k.value) != size for k in self.keys) or any(
            b.at <= a.at for a, b in zip(self.keys, self.keys[1:])
        ):
            raise ValueError("Use increasing times and a consistent vector size")
        return self


class Performance(Contract):
    clip: Text
    offset: float = Field(default=0, ge=0)
    speed: Positive = 1
    loop: bool = False
    blend: float = Field(default=0, ge=0)


class Clip(Performance):
    start: float = Field(ge=0)
    duration: Positive


class Model(Contract):
    asset: Annotated[Text, Field(pattern=r"^assets/.+\.(glb|gltf)$")]
    scene: Text | None = None
    units: Positive = 1
    rotation: XYZ = Field(default_factory=lambda: [0, 0, 0])
    offset: XYZ = Field(default_factory=lambda: [0, 0, 0])
    override_material: bool = False
    clips: list[Clip] = Field(default_factory=list, max_length=256)
    channels: list[Channel] = Field(default_factory=list, max_length=512)


class Socket(Contract):
    """Constrain a prop to a named glTF node or joint during a contact interval."""

    target: Name
    node: Text
    bone: bool = False
    start: float | Cue = 0
    end: float | Cue | None = None
    offset: XYZ = Field(default_factory=lambda: [0, 0, 0])
    blend: float = Field(default=0, ge=0)
    orient: bool = True


class Spray(Contract):
    count: int = Field(ge=1, le=100000)
    seed: int = Field(default=1, ge=0, le=4294967295)
    lifetime: Positive = 2
    duration: float = Field(default=0, ge=0)
    continuous: bool = False
    offset: XYZ = Field(default_factory=lambda: [0, 0, 0])
    extent: XYZ = Field(default_factory=lambda: [0, 0, 0])
    velocity: XYZ = Field(default_factory=lambda: [0, -60, 0])
    spread: XYZ = Field(default_factory=lambda: [50, 50, 50])
    gravity: XYZ = Field(default_factory=lambda: [0, 0, 0])
    turbulence: float = Field(default=0, ge=0)
    size: Positive = 6
    alpha: Unit = 0.6
    colors: list[Hex] = Field(min_length=1, max_length=16)
    blend: Literal["add", "normal"] = "add"
    space: Literal["local", "world"] = "world"


def direct(scene):
    rig = scene["rig"]
    start = scene["scene"]["start_seconds"]
    duration = scene["scene"]["end_seconds"] - start

    def local(value):
        if not isinstance(value, dict):
            return value
        from lib.animation_direction import cue_time

        return cue_time(scene["timing"]["events"], value) - start

    for light in (rig["style"].get("lighting") or {}).get("lights", []):
        for k in light.get("keys", []):
            if k.get("event"):
                k["at"] = local({"event": k["event"], "edge": k["edge"], "offset": k["at"]})
        keys = light.get("keys", [])
        if any(not 0 <= k["at"] <= duration + 1e-6 for k in keys) or any(
            b["at"] <= a["at"] for a, b in pairwise(keys)
        ):
            raise ValueError("Use increasing light key times within the scene")
    if any(shot.get("dof") or shot.get("ssao") for shot in rig["shots"]) and not any(
        n.get("depth") is not None for n in rig["nodes"].values()
    ):
        raise ValueError("DOF and SSAO require spatial geometry")
    for name, node in rig["nodes"].items():
        model = node.get("model3d")
        if anchor := node.get("socket3d"):
            other = rig["nodes"].get(anchor["target"])
            if (
                not other
                or not other.get("model3d")
                or other.get("socket3d")
                or not rig.get("depth_range")
                or node["depth"] is None
                or node["cable"]
                or node.get("body")
            ):
                raise ValueError(
                    f"{name}: socket3d needs a free spatial prop and a glTF target in the same volume"
                )
            anchor["start"] = local(anchor["start"])
            anchor["end"] = duration if anchor["end"] is None else local(anchor["end"])
            if not 0 <= anchor["start"] < anchor["end"] <= duration + 1e-6:
                raise ValueError(f"{name}: invalid socket interval")
        if model and (node["depth"] is None or node["cable"]):
            raise ValueError(f"{name}: model3d requires a spatial proxy")
        for step in rig["channels"][name]:
            move = rig["moves"][step["id"]]
            if move.get("gpu_particles") and node["depth"] is None:
                raise ValueError(f"{name}: GPU particles need a spatial emitter")
            if action := move.get("performance"):
                if not model:
                    raise ValueError(f"{name}: performance needs model3d")
                low, high = move.get("window") or (0, 1)
                length = step["to"] - step["from"]
                model["clips"].append(
                    dict(
                        **action, start=step["from"] - start + low * length, duration=(high - low) * length
                    )
                )
        if model:
            if model["override_material"] and not node["parts"][0].get("pbr"):
                raise ValueError(f"{name}: material override needs a PBR or Toon surface")
            clips = model["clips"]
            clips.sort(key=lambda c: c["start"])
            for i, clip in enumerate(clips):
                if (
                    clip["start"] >= duration
                    or clip["blend"] > clip["duration"]
                    or (i and clips[i - 1]["start"] == clip["start"])
                    or (clip["blend"] and (not i or clips[i - 1]["clip"] == clip["clip"]))
                ):
                    raise ValueError(f"{name}: invalid model clip timing")
    for shot in rig["shots"]:
        if focus := shot.get("dof"):
            for key in (focus["focus"], focus["end_focus"]):
                if isinstance(key, str) and (key not in rig["nodes"] or rig["nodes"][key]["depth"] is None):
                    raise ValueError(f"Unknown spatial focus {key}")


def _document(raw):
    if not raw.startswith(b"glTF"):
        return json.loads(raw), None
    if len(raw) < 20 or struct.unpack_from("<II", raw, 4) != (2, len(raw)):
        raise ValueError("Expected GLB 2.0 with a valid length")
    chunks = {}
    offset = 12
    while offset < len(raw):
        if offset + 8 > len(raw):
            raise ValueError("Truncated GLB header")
        length, kind = struct.unpack_from("<I4s", raw, offset)
        offset += 8
        if offset + length > len(raw) or length % 4:
            raise ValueError("Invalid GLB chunk length")
        if kind in chunks or (not chunks and kind != b"JSON"):
            raise ValueError("Invalid GLB chunk order")
        chunks[kind] = raw[offset : offset + length]
        offset += length
    if b"JSON" not in chunks:
        raise ValueError("Missing glTF document")
    return json.loads(chunks[b"JSON"]), chunks.get(b"BIN\0")


def _validate_scene(doc):
    """Reject broken hierarchy and unbounded allocations before starting the WebGL renderer."""
    if (
        not isinstance(doc, dict)
        or doc.get("asset", {}).get("version") != "2.0"
        or not all(
            isinstance(doc.get(k), list) and doc[k] for k in ("scenes", "meshes", "nodes", "buffers")
        )
    ):
        raise ValueError("Expected a glTF 2.0 mesh scene")
    nodes = doc["nodes"]

    def index(collection, number):
        if type(number) is not int or not 0 <= number < len(collection):
            raise ValueError("Invalid glTF reference")
        return collection[number]

    if len(nodes) > 16384 or not 0 <= doc.get("scene", 0) < len(doc["scenes"]):
        raise ValueError("Unsupported glTF scene size or index")
    parent = set()
    for node in nodes:
        if "mesh" in node:
            index(doc["meshes"], node["mesh"])
        if "skin" in node:
            index(doc.get("skins", []), node["skin"])
        for child in node.get("children", []):
            index(nodes, child)
            if child in parent:
                raise ValueError("A glTF node cannot have two parents")
            parent.add(child)
    for scene in doc["scenes"]:
        for root in scene.get("nodes", []):
            index(nodes, root)
            if root in parent:
                raise ValueError("A scene must start at a glTF root")
    stack = [(i, 0) for i in range(len(nodes)) if i not in parent]
    visited = 0
    while stack:
        i, depth = stack.pop()
        if depth > 256:
            raise ValueError("Excessively deep glTF hierarchy")
        visited += 1
        stack.extend((child, depth + 1) for child in nodes[i].get("children", []))
    if visited != len(nodes):
        raise ValueError("Cyclic glTF hierarchy")
    for skin in doc.get("skins", []):
        for joint in skin["joints"]:
            index(nodes, joint)
    for mesh in doc["meshes"]:
        if not mesh.get("primitives"):
            raise ValueError("Expected glTF mesh primitives")
        for part in mesh["primitives"]:
            if "POSITION" not in part.get("attributes", {}):
                raise ValueError("Missing glTF position attribute")
    total = 0
    for attr in doc.get("accessors", []):
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}.get(
            attr["type"]
        )
        if not width or not 0 < attr["count"] <= 16000000:
            raise ValueError("Invalid glTF accessor")
        total += width * attr["count"] * 4
        if total > 384 * 1024**2:
            raise ValueError("Expanded glTF accessors exceed 384 MiB")
        if "bufferView" in attr:
            index(doc.get("bufferViews", []), attr["bufferView"])


def load_models(rig, approve):
    """Resolve every dependency through the same project policy as still textures."""
    result = {}
    budget = 96 * 1024**2
    pixels = 0

    def read(path, extensions):
        nonlocal budget
        p = approve(path, extensions)
        budget -= p.stat().st_size
        if budget < 0:
            raise ValueError("glTF assets exceed 96 MiB per scene")
        return p.read_bytes()

    def resource(uri, types):
        if uri.startswith("data:") and ";base64," in uri:
            return base64.b64decode(uri.split(",", 1)[1], validate=True)
        parts = urlsplit(uri)
        name = Path(unquote(parts.path))
        if (
            parts.scheme
            or parts.netloc
            or parts.query
            or parts.fragment
            or name.is_absolute()
            or "\\" in str(name)
        ):
            raise ValueError("glTF resources must be local to assets/")
        return read(str(Path(asset).parent / name), types)

    for node in rig["nodes"].values():
        if not (model := node.get("model3d")):
            continue
        asset = model["asset"]
        if asset in result:
            continue
        doc, binary = _document(read(asset, {".glb", ".gltf"}))
        _validate_scene(doc)
        if any(
            ext in doc.get("extensionsUsed", [])
            for ext in ("KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_texture_basisu")
        ):
            raise ValueError("Export glTF with uncompressed geometry and standard image textures")
        buffers = []
        for i, entry in enumerate(doc.get("buffers", [])):
            if "uri" not in entry and i != 0:
                raise ValueError("Only the first GLB buffer may use the binary chunk")
            data = resource(entry["uri"], {".bin"}) if "uri" in entry else binary
            if data is None or not 0 < entry["byteLength"] <= len(data):
                raise ValueError("Missing or incomplete glTF buffer")
            buffers.append(data)
        views = doc.get("bufferViews", [])
        for view in views:
            off = view.get("byteOffset", 0)
            if (
                not 0 <= view["buffer"] < len(buffers)
                or off < 0
                or view["byteLength"] <= 0
                or off + view["byteLength"] > len(buffers[view["buffer"]])
            ):
                raise ValueError("Invalid glTF buffer view")
        images = []
        for entry in doc.get("images", []):
            if "uri" in entry:
                data = resource(entry["uri"], {".png", ".jpg", ".jpeg", ".webp"})
            else:
                if not 0 <= entry.get("bufferView", -1) < len(views):
                    raise ValueError("Missing glTF image view")
                view = views[entry["bufferView"]]
                offset = view.get("byteOffset", 0)
                data = buffers[view["buffer"]][offset : offset + view["byteLength"]]
            with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "WEBP")) as image:
                pixels += math.prod(image.size)
                if max(image.size) > 4096 or pixels > 33554432 or getattr(image, "is_animated", False):
                    raise ValueError("Use still glTF textures up to 4096px and 32 MP per scene")
                image.verify()
            images.append(data)

        def encode(values):
            return [base64.b64encode(v).decode("ascii") for v in values]

        for item in doc.get("images", []) + doc.get("buffers", []):
            item.pop("uri", None)
        result[asset] = {"doc": doc, "buffers": encode(buffers), "images": encode(images)}
    return result


def inventory(models):
    catalog = {}
    for path, model in models.items():
        doc = model["doc"]
        nodes = doc["nodes"]
        labels = [n.get("name") or f"node_{i}" for i, n in enumerate(nodes)]
        skins = [s["joints"] for s in doc.get("skins", [])]
        morphs = [max(len(p.get("targets", [])) for p in mesh["primitives"]) for mesh in doc["meshes"]]
        catalog[path] = {
            "content_hash": digest(model),
            "scenes": [scene.get("name") for scene in doc["scenes"]],
            "default_scene": doc.get("scene", 0),
            "nodes": labels,
            "children": [n.get("children", []) for n in nodes],
            "meshes": [n.get("mesh") for n in nodes],
            "clips": [a.get("name") or f"anim_{i}" for i, a in enumerate(doc.get("animations", []))],
            "skins": skins,
            "bones": [[labels[i] for i in skin] for skin in skins],
            "morphs": morphs,
        }
    return catalog


def validate_instances(rig, catalog):
    for name, instance in rig["nodes"].items():
        if socket := instance.get("socket3d"):
            host = rig["nodes"].get(socket["target"], {}).get("model3d")
            if not host:
                raise ValueError(f"{name}: unknown socket target")
            source = catalog[host["asset"]]
            labels = list(chain.from_iterable(source["bones"])) if socket["bone"] else source["nodes"]
            if labels.count(socket["node"]) != 1:
                raise ValueError(f"{name}: unknown or ambiguous attachment node {socket['node']}")
        if not (model := instance.get("model3d")):
            continue
        record = catalog[model["asset"]]
        if model["scene"] and record["scenes"].count(model["scene"]) != 1:
            raise ValueError(f"{name}: unknown or ambiguous glTF scene")
        for clip in model["clips"]:
            if record["clips"].count(clip["clip"]) != 1:
                raise ValueError(f"{name}: missing or ambiguous animation {clip['clip']}")
        for channel in model["channels"]:
            node = channel["node"]
            labels = list(chain.from_iterable(record["bones"])) if channel["bone"] else record["nodes"]
            if labels.count(node) != 1:
                raise ValueError(f"{name}: missing or ambiguous glTF node {node}")
            if channel["property"] == "weights":
                mesh = record["meshes"][labels.index(node)]
                if mesh is None or record["morphs"][mesh] != len(channel["keys"][0]["value"]):
                    raise ValueError(f"{name}/{node}: morph weight count mismatch")
