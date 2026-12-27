"""Metallic-roughness materials and offline, project-bound lighting assets."""

import base64
import math
import re
from typing import Annotated, Literal

from PIL import Image
from pydantic import Field, model_validator

from lib.pixi_assets import LightKey, Shader, Toon
from lib.production_plan import Contract, Text
from lib.animation_design import Hex, Unit

Triple = Annotated[list[float], Field(min_length=3, max_length=3)]
ImagePath = Annotated[Text, Field(pattern=r"^assets/.+\.(png|webp|jpg|jpeg)$")]


class Surface(Contract):
    toon: Toon | None = None
    shader: Shader | None = None
    metallic: Unit = 0
    roughness: Unit = 0.45
    ior: float = Field(default=1.5, ge=1, le=3)
    base_color_map: ImagePath | None = None
    metallic_roughness_map: ImagePath | None = None
    normal_map: ImagePath | None = None
    normal_scale: float = Field(default=1, ge=0, le=8)
    occlusion_map: ImagePath | None = None
    occlusion_strength: Unit = 1
    emissive_map: ImagePath | None = None
    emissive: Hex | None = None
    emission_strength: float = Field(default=1, ge=0, le=100)
    specular: Unit = 1
    clearcoat: Unit = 0
    coat_roughness: Unit = 0.15
    transmission: Unit = 0
    thickness: float = Field(default=0, ge=0)
    sheen: Hex | None = None
    sheen_roughness: Unit = 0.4
    iridescence: Unit = 0
    anisotropy: Unit = 0
    double_sided: bool = False
    cast_shadow: bool = True
    receive_shadow: bool = True


class Light(Contract):
    keys: list[LightKey] = Field(default_factory=list, max_length=256)
    kind: Literal["directional", "point", "spot"] = "directional"
    color: Hex = "#FFFFFF"
    intensity: float = Field(default=2.5, ge=0)
    position: Triple
    target: Triple = Field(default_factory=lambda: [0, 0, 0])
    shadows: bool = False
    range: float = Field(default=0, ge=0)
    cone_angle: float = Field(default=35, gt=0, lt=90)
    penumbra: Unit = 0.2

    @model_validator(mode="after")
    def aim(self):
        position, target = self.position, self.target
        if self.kind != "point":
            for frame in [self, *self.keys]:
                position, target = frame.position or position, frame.target or target
                if position == target:
                    raise ValueError("Light position must differ from its target")
        if self.kind == "point" and self.shadows:
            raise ValueError("Use a directional or spot light for shadows")
        return self


class Lighting(Contract):
    exposure: float = Field(default=1, gt=0, le=32)
    tone_mapping: Literal["aces", "reinhard", "uncharted2", "none"] = "aces"
    environment: Annotated[Text, Field(pattern=r"^(studio|none|assets/.+\.hdr)$")] = "studio"
    environment_strength: float = Field(default=1, ge=0, le=32)
    lights: list[Light] = Field(default_factory=lambda: [Light(position=[-3, -5, 4])], max_length=8)


def textures(rig):
    files = {}
    for node in rig["nodes"].values():
        for part in node["parts"]:
            for k, path in (part.get("pbr") or {}).items():
                if k.endswith("_map") and path:
                    files[path] = {".png", ".webp", ".jpeg", ".jpg"}
    env = (rig["style"].get("lighting") or {}).get("environment")
    if env and env.endswith(".hdr"):
        files[env] = {".hdr"}
    return files


def load_maps(project, rig):
    from lib.artwork import _local

    result = {}
    total = 0
    pixels = 0
    for rel in textures(rig):
        path = _local(project, rel)
        total += path.stat().st_size
        if total > 48 * 1024**2:
            raise ValueError("Texture files exceed 48 MiB per scene")
        raw = path.read_bytes()
        if path.suffix == ".hdr":
            size = re.search(rb"\n\n-Y (\d+) \+X (\d+)\n", raw[:8192])
            if not size or not raw.startswith((b"#?RADIANCE", b"#?RGBE")):
                raise ValueError(f"{rel}: expected Radiance RGBE")
            h, w = map(int, size.groups())
            if w != 2 * h or not 0 < h <= 2048:
                raise ValueError("Use a 2:1 HDR panorama up to 4096 x 2048")
        else:
            with Image.open(path, formats=("PNG", "JPEG", "WEBP")) as im:
                if getattr(im, "is_animated", False) or max(im.size) > 4096:
                    raise ValueError(f"{rel}: expected a still texture up to 4096 x 4096")
                w, h = im.size
                im.verify()
        pixels += w * h
        if pixels > 33554432:
            raise ValueError("Texture budget exceeds 32 megapixels")
        result[rel] = base64.b64encode(raw).decode("ascii")
    return result


def face_attributes(part, index, vertices, count):
    """Local UVs and smooth normals along the sides of round parts, in Pixi's Y-up space."""
    w, h = part["size"]
    d = part["thickness"]
    angle = math.radians(part["angle"])
    c, s = math.cos(angle), math.sin(angle)
    if part["kind"] == "sphere":
        from lib.animation_camera import sphere_faces, sphere_point

        uv = sphere_faces()[index]
        normals = []
        for point in uv:
            x, y, z = sphere_point(*point)
            x, y, z = x / w, y / h, z / d
            length = math.hypot(x, y, z)
            normals.append([(c * x - s * y) / length, -(s * x + c * y) / length, z / length])
        return dict(uv=uv, normals=normals)
    if index < 2:
        scale = part["taper"] if index == 0 else 1
        uv = []
        for x, y, z in vertices:
            x -= part["position"][0]
            y -= part["position"][1]
            uv.append([0.5 + (c * x + s * y) / (w * scale), 0.5 + (z - part["offset_z"]) / (d * scale)])
        normals = [[0, 1 if index == 0 else -1, 0]] * len(vertices)
    else:
        i = index - 2
        rounded = part["kind"] == "cylinder"
        u, v = (i / count, (i + 1) / count) if rounded else (0, 1)
        uv = [[u, 0], [v, 0], [v, 1], [u, 1]]

        def normal(j):
            a = j * math.tau / count
            x, y, z = math.sin(a) / w, (part["taper"] - 1) / (2 * h), math.cos(a) / d
            length = math.hypot(x, y, z)
            return [(c * x - s * y) / length, -(s * x + c * y) / length, z / length]

        if not rounded:
            # Rectangle sides run left, front, right, back.
            x, z = ((-1, 0), (0, 1), (1, 0), (0, -1))[i]
            y = (part["taper"] - 1) * (w if x else d) / (2 * h)
            length = math.hypot(x, y, z)
            normals = [[(c * x - s * y) / length, -(s * x + c * y) / length, z / length]] * 4
        else:
            normals = [normal(j) for j in (i - 1, i, i, i - 1)]
    return dict(uv=uv, normals=normals)
