"""Director interchange, with the same strict types as the production plan."""

from typing import Annotated, Literal

from pydantic import Field, model_validator

from lib.production_plan import Contract, Name, Text

Color = Annotated[str, Field(pattern="^#[0-9A-Fa-f]{6}$")]
Time = Annotated[float, Field(ge=0)]


class Source(Contract):
    id: Name
    path: Text
    attribution: Text
    rights: Text


class Observation(Contract):
    source: Name | None = None
    at: Time = 0
    evidence: Text
    retain: Text
    change: Text


class Landmark(Contract):
    """Bind a recognisable local feature to a specific piece of artwork."""

    scene: Name
    subject: Name
    kind: Literal["architecture", "terrain", "vegetation", "object", "other"]
    feature: Text
    treatment: Text
    source: Name | None = None
    assumption: Text | None = None
    at: Time = 0

    @model_validator(mode="after")
    def evidence(self):
        if bool(self.source) == bool(self.assumption):
            raise ValueError("Supply a local reference ID or explicitly label the unverified assumption")
        return self


class Research(Contract):
    question: Text
    landmarks: list[Landmark] = Field(default_factory=list, max_length=512)
    sources: list[Source] = Field(default_factory=list, max_length=12)
    observations: list[Observation] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def coverage(self):
        ids = {s.id for s in self.sources}
        if any(item.source and item.source not in ids for item in self.landmarks):
            raise ValueError("Unknown landmark reference source")
        if len(ids) != len(self.sources) or ids != {o.source for o in self.observations if o.source}:
            raise ValueError("Give every source a unique ID and an observation")
        return self


class StoryBeat(Contract):
    scene: Name
    purpose: Text
    emotion: Text
    intensity: float = Field(ge=0, le=1)
    reveal: Text


class Motif(Contract):
    id: Name
    meaning: Text
    appearances: dict[Name, Name] = Field(min_length=1)


class Connection(Contract):
    outgoing: Name
    incoming: Name
    kind: Literal["motion", "graphic", "occlusion", "eyeline", "sound", "contrast", "continuation"]
    reason: Text
    motif: Name | None = None


class Story(Contract):
    concept: Text
    opening_promise: Text
    payoff: Text
    beats: list[StoryBeat] = Field(min_length=1, max_length=512)
    motifs: list[Motif] = Field(min_length=1, max_length=64)
    connections: list[Connection] = Field(default_factory=list, max_length=511)


class CreativeBrief(Contract):
    story: Story | None = None
    author: Text | None = None
    premise: Text
    viewer_change: Text
    visual_strategy: Text
    alternatives_rejected: list[Text] = Field(min_length=1)
    success_test: Text
    avoid: list[Text] = Field(min_length=1)


class StyleBible(Contract):
    shape_language: Text
    typography: Text
    materials: Text
    lighting: Text
    motion: Text
    palette: list[Color] = Field(min_length=2, max_length=64)
    forbidden: list[Text] = Field(min_length=1)


class Grade(Contract):
    purpose: Text
    background: Color
    focus: Color
    fills: dict[Name, Color] = Field(default_factory=dict)

    @model_validator(mode="after")
    def separate(self):
        if self.background.lower() == self.focus.lower():
            raise ValueError("Separate the focus from the background")
        return self


class ColorScript(Contract):
    scenes: dict[Name, Grade] = Field(min_length=1)


class Cause(Contract):
    id: Name
    scene: Name
    event: Name
    subject: Name
    visible_change: Text
    after: list[Name] = Field(default_factory=list)


class CausalGraph(Contract):
    nodes: list[Cause] = Field(min_length=1, max_length=2048)


class Lens(Contract):
    start: int = Field(ge=0)
    focal_mm: float = Field(ge=8, le=500)
    sensor_mm: float = Field(default=36, ge=4, le=100)
    motivation: Text


class Coverage(Contract):
    """Bind a shot size or rider camera to a manual start beat."""

    start: int = Field(ge=0)
    size: Literal["wide", "medium", "close", "extreme-close"] | None = None
    observer: Name | None = None

    @model_validator(mode="after")
    def mode(self):
        if bool(self.size) == bool(self.observer):
            raise ValueError("Choose a shot size or an observer for POV tracking")
        return self


class Cut(Contract):
    start: int = Field(ge=0)
    kind: Literal["motion", "graphic", "eyeline", "occlusion"]
    outgoing: Name
    incoming: Name
    reason: Text
    transition_seconds: float | None = Field(default=None, gt=0, le=30)
    gaze: Annotated[list[Annotated[float, Field(ge=0, le=1)]], Field(min_length=2, max_length=2)] | None = (
        None
    )

    @model_validator(mode="after")
    def direction(self):
        if self.transition_seconds and (self.kind != "graphic" or self.start == 0):
            raise ValueError("Shape transitions need a graphic cut inside a scene")
        if bool(self.gaze) != (self.kind == "eyeline"):
            raise ValueError("Specify a normalized gaze destination only for an eyeline cut")
        return self


class CameraIntent(Contract):
    start: int = Field(ge=0)
    move: Literal["push", "pull", "rise", "descend", "pan", "orbit", "track", "locked", "hold"]
    subject: Name | None = None


class Contact(Contract):
    subject: Name
    support: Name
    kind: Literal["suspended", "contact"] = "contact"
    start: int = Field(default=0, ge=0)
    end: int | None = Field(default=None, ge=0)
    tolerance: float = Field(default=2, ge=0, le=100)
    anchor: Annotated[list[float], Field(min_length=3, max_length=3)] | None = None
    socket: Annotated[list[float], Field(min_length=3, max_length=3)] | None = None

    @model_validator(mode="after")
    def pair(self):
        if self.subject == self.support or (self.anchor is None) != (self.socket is None):
            raise ValueError("Use two distinct solids and supply both pivot-relative anchors or neither")
        return self


class Constraints(Contract):
    contacts: list[Contact] = Field(default_factory=list, max_length=64)
    initial: dict[Name, Literal["visible", "hidden", "still"]] = Field(default_factory=dict)
    hidden_until: dict[Name, Name] = Field(default_factory=dict)


class CameraPlan(Contract):
    intents: list[CameraIntent] = Field(default_factory=list, max_length=48)
    lenses: list[Lens] = Field(default_factory=list, max_length=24)
    safe_margin: float = Field(default=0.05, ge=0, lt=0.5)
    axis: Literal["free", "left-to-right", "right-to-left", "locked"] = "free"
    captions: list[Name] = Field(default_factory=list, max_length=64)
    coverage: list[Coverage] = Field(default_factory=list, max_length=24)
    cuts: list[Cut] = Field(default_factory=list, max_length=24)

    @model_validator(mode="after")
    def distinct(self):
        if len(self.captions) != len(set(self.captions)):
            raise ValueError("Duplicate caption node")
        for rows in (self.coverage, self.cuts):
            if len({r.start for r in rows}) != len(rows):
                raise ValueError("Use one coverage and one cut per shot start")
        return self


class Panel(Contract):
    scene: Name
    at: Time
    film_at: Time
    focus: Name
    action: Text
    shot: int = Field(ge=0)
    renderer: Literal["pixijs", "threejs"]
    framing: Text
    purpose: Text
    box: list[float] = Field(min_length=4, max_length=4)


class Storyboard(Contract):
    panels: list[Panel] = Field(min_length=1)


class Finding(Contract):
    at: Time
    severity: Literal["note", "fix"]
    category: Literal[
        "meaning", "composition", "color", "camera", "motion", "continuity", "type", "audio", "other"
    ]
    symptom: Text
    correction: Text


class Decision(Contract):
    check: Text
    decision: Literal["keep", "revise"]
    reason: Text


class Facts(Contract):
    shots: int = Field(ge=1)
    captions: int = Field(ge=0)
    sections: int = Field(ge=0)


class FirstViewing(Contract):
    reviewer: Text
    independent: Literal[True]
    recall: list[Text] = Field(min_length=1)
    experience: Text
    unclear: Text


class Assessment(Contract):
    art: Text
    editing: Text
    technical: Text
    audience: Text


class VisualReview(Contract):
    scope: Literal["animatic", "style-frames", "scene", "blind", "cut"]
    decisions: list[Decision] = Field(default_factory=list, exclude_if=lambda v: not v)
    facts: Facts | None = Field(default=None, exclude_if=lambda v: v is None)
    first_viewing: FirstViewing | None = Field(default=None, exclude_if=lambda v: v is None)
    assessment: Assessment | None = Field(default=None, exclude_if=lambda v: v is None)
    id: Name
    revision: Text
    at: Time
    accepted: bool
    observation: Text
    findings: list[Finding] = Field(default_factory=list, max_length=80)

    @model_validator(mode="after")
    def verdict(self):
        if self.accepted == any(f.severity == "fix" for f in self.findings):
            raise ValueError("Resolve all fixes before acceptance. Rejection needs a timed correction")
        return self


class HostUsage(Contract):
    """Optional host counters. Cached input is a subset of total input."""

    event_id: Text = Field(max_length=128)
    operation: Name
    scene: Name | None = None
    input_tokens: int = Field(ge=0)
    cached_input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(ge=0)
    seconds: float = Field(ge=0)
    revision_reason: Text | None = Field(default=None, max_length=400)

    @model_validator(mode="after")
    def totals(self):
        if self.cached_input_tokens > self.input_tokens:
            raise ValueError("Cached tokens must be included in input_tokens")
        return self


SCHEMAS = dict(
    host_usage=HostUsage,
    research=Research,
    creative_brief=CreativeBrief,
    style_bible=StyleBible,
    color_script=ColorScript,
    causal_graph=CausalGraph,
    camera_plan=CameraPlan,
    constraints=Constraints,
    storyboard=Storyboard,
    visual_review=VisualReview,
)


class Replacement(Contract):
    path: list[Name | Annotated[int, Field(ge=0)]] = Field(min_length=2, max_length=24)
    value: object


class Repair(Contract):
    id: Name
    revision: Text
    changes: list[Replacement] = Field(min_length=1, max_length=32)
