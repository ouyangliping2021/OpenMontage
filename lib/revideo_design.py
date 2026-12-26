"""Data-only authoring controls shared by staged and legacy Revideo plans."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from lib.production_plan import Contract, Name, Text

Pair = Annotated[list[float], Field(min_length=2, max_length=2)]
Unit = Annotated[float, Field(ge=0, le=1)]
Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")]
FractionPair = Annotated[list[Unit], Field(min_length=2, max_length=2)]
Ease = Literal[
    "linear",
    "smooth",
    "in",
    "out",
    "spring",
    "back",
    "gravity",
    "expo_in",
    "expo_out",
    "expo_in_out",
    "quint_in",
    "quint_out",
    "quint_in_out",
    "circ_in",
    "circ_out",
    "circ_in_out",
    "cubic_bezier",
]


class Timing(Contract):
    ease: Ease | None = None
    bezier: Annotated[list[float], Field(min_length=4, max_length=4)] | None = None
    damping: float | None = Field(default=None, gt=0, le=100)
    overshoot: float | None = Field(default=None, ge=0, le=10)
    window: FractionPair | None = None

    @model_validator(mode="after")
    def timing(self):
        if self.window and self.window[0] >= self.window[1]:
            raise ValueError("window needs increasing start and end fractions")
        if self.bezier:
            if self.ease not in (None, "cubic_bezier") or any(not 0 <= x <= 1 for x in self.bezier[::2]):
                raise ValueError("Use cubic_bezier and x controls in [0,1]")
            self.ease = "cubic_bezier"
        if self.ease == "cubic_bezier" and not self.bezier:
            raise ValueError("cubic_bezier requires [x1,y1,x2,y2]")
        return self


class GradientStop(Contract):
    offset: Unit
    color: Hex


class Gradient(Contract):
    kind: Literal["linear", "radial"]
    start: Pair = Field(default_factory=lambda: [0, 0])
    end: Pair = Field(default_factory=lambda: [0, 0])
    radius: float = Field(default=100, gt=0)
    stops: list[GradientStop] = Field(min_length=2, max_length=32)

    @model_validator(mode="after")
    def ordered(self):
        if self.kind == "linear" and self.start == self.end:
            raise ValueError("Linear gradients need two different endpoints")
        if any(a.offset > b.offset for a, b in zip(self.stops, self.stops[1:])):
            raise ValueError("Order color stops by offset")
        return self


class Drawing(Contract):
    part: int = Field(default=0, ge=0)
    trim_start: FractionPair | None = None
    trim_end: FractionPair | None = None
    dash_offset: Pair | None = None
    stroke_width: Pair | None = None
    morph: str | None = Field(default=None, min_length=1, max_length=50000)

    @model_validator(mode="after")
    def widths(self):
        if self.stroke_width and min(self.stroke_width) < 0:
            raise ValueError("Negative stroke width")
        return self


class Emitter(Contract):
    seed: int = Field(default=1, ge=0, le=4294967295)
    count: int = Field(ge=1, le=2000)
    lifetime: float = Field(gt=0, le=60)
    duration: float = Field(default=0, ge=0, le=60)
    offset: float = 0
    anchor: FractionPair = Field(default_factory=lambda: [0.5, 0.5])
    speed: Pair = Field(default_factory=lambda: [20, 100])
    direction: float = -90
    spread: float = Field(default=60, ge=0, le=360)
    turbulence: float = Field(default=0, ge=0)
    gravity: float = 0
    size: Pair = Field(default_factory=lambda: [2, 5])
    colors: list[Hex] = Field(min_length=1, max_length=32)
    shape: Literal["disc", "spark", "confetti", "trail"] = "disc"

    @model_validator(mode="after")
    def ranges(self):
        if min(self.size) <= 0 or self.size[0] > self.size[1] or self.speed[0] > self.speed[1]:
            raise ValueError("Use increasing emitter ranges and positive sizes")
        return self


class Transition(Contract):
    kind: Literal["wipe", "iris", "mask", "shape_match"]
    duration: float = Field(gt=0, le=30)
    direction: Literal["left", "right", "up", "down"] = "right"
    center: FractionPair = Field(default_factory=lambda: [0.5, 0.5])
    path: str | None = Field(default=None, max_length=10000)
    source: Name | None = None
    target: Name | None = None

    @model_validator(mode="after")
    def controls(self):
        if self.kind == "mask" and not self.path:
            raise ValueError("Supply a closed SVG mask path around the origin")
        if self.kind == "shape_match" and not (self.source and self.target):
            raise ValueError("Select outgoing source and incoming target")
        return self


class Shutter(Contract):
    samples: int = Field(default=5, ge=2, le=16)
    angle: float = Field(default=180, gt=0, le=360)


class BeatGrid(Contract):
    bpm: float = Field(gt=0, le=600)
    origin: float = 0
    beats: dict[Name, float] = Field(min_length=1)


class Cue(Contract):
    event: Name
    edge: Literal["start", "end", "contact", "peak", "peak_speed", "release", "settle"] = "start"
    offset: float = 0


class Sound(Cue):
    asset: Text
    gain: float = Field(default=1, ge=0, le=4)


class Reactive(Contract):
    asset: Text
    gain: float = Field(default=1, gt=0, le=10)
    channel: Literal["scale", "opacity"] = "scale"
    offset: float = 0
    smoothing: float = Field(default=0.05, ge=0, le=2)


def ease(t, kind, style, move=None):
    if t <= 0 or t >= 1:
        return t
    move = move or {}
    if kind == "spring":
        import math

        k = move.get("damping") or style["damping"]
        return (1 - math.exp(-k * t) * math.cos(4 * math.pi * t)) / -math.expm1(-k)
    if kind == "back":
        s = move["overshoot"] if move.get("overshoot") is not None else style["overshoot"]
        return 1 + (s + 1) * (t - 1) ** 3 + s * (t - 1) ** 2
    if kind == "cubic_bezier":
        x1, y1, x2, y2 = move["bezier"]

        def cubic(u, a, b):
            return u * (3 * (1 - u) ** 2 * a + 3 * u * (1 - u) * b + u * u)

        lo, hi = 0.0, 1.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if cubic(mid, x1, x2) < t:
                lo = mid
            else:
                hi = mid
        return cubic((lo + hi) / 2, y1, y2)
    if "_" in kind:
        family, mode = kind.split("_", 1)

        def base(x):
            if family == "quint":
                return x**5
            if family == "expo":
                return (2 ** (10 * x) - 1) / 1023
            return 1 - max(0, 1 - x * x) ** 0.5

        if mode == "in_out":
            return base(2 * t) / 2 if t < 0.5 else 1 - base(2 - 2 * t) / 2
        return base(t) if mode == "in" else 1 - base(1 - t)
    return {"smooth": t * t * (3 - 2 * t), "linear": t, "in": t * t, "gravity": t * t, "out": t * (2 - t)}[
        kind
    ]
