"""Write a film plan and one editable scene design for PixiJS Direct."""

import argparse
from pathlib import Path

import yaml

COLORS = dict(
    ink="#112F42",
    pine="#125254",
    jade="#218879",
    mint="#8FCDAB",
    haze="#BEDDC4",
    gold="#F5B33D",
    sun="#FFCC63",
    cream="#FFF3CF",
    coral="#E05035",
    clay="#AC3426",
    blue="#1D66BA",
    sea="#3499C7",
    sky="#83D1D9",
    paper="#FBEACA",
    white="#FFFEED",
)


def oval(m, x, y, w, h, angle=0):
    return dict(kind="ellipse", material=m, position=[x, y], size=[w, h], angle=angle)


def rect(m, x, y, w, h, r=0):
    return dict(kind="rect", material=m, position=[x, y], size=[w, h], radius=r)


def path(m, d):
    return dict(kind="path", material=m, data=d)


def shot(start=0, **kw):
    if "target" not in kw:
        kw.setdefault("center", [480, 270])
    return dict(
        start=start,
        framing="Keep cause and consequence in the same frame",
        purpose="Trace attention through the change",
        **kw,
    )


class Study:
    def __init__(self, name, premise, trigger, result, invariant, beats):
        self.name = name
        self.routes = {}
        self.shape_language = "Round organic forms with cut edges"
        self.required_angles = []
        self.plan = dict(
            mode="auto",
            method="code_only",
            runtime="pixijs",
            request=premise,
            intent=result,
            audience="Curious young readers",
            core_strength=trigger,
            success_test="Cover words and identify the change and its cause. " + invariant,
            resolution="960x540",
            duration_seconds=6,
            research="none",
            steps=[dict(name="compose", goal=result, skills=["code", "compose"], tools=["pixijs_compose"])],
        )
        self.events = dict(
            initial=premise,
            trigger=trigger,
            result=result,
            invariants=[invariant],
            cues={f"cue{i}": t for i, (t, _, _) in enumerate(beats)},
            steps=[],
        )
        self.staging = dict(
            continuity=invariant,
            beats=[
                dict(at=f"cue{i}", focus=n, action=a, cue=f"Follow the silhouette of {n}", state=a)
                for i, (_, n, a) in enumerate(beats)
            ],
        )
        self.sets = dict(
            subjects=[],
            world="A warm valley, with hills set behind the stage and leaves in front",
            objects={},
        )
        self.layout = dict(
            camera="Wide cut-paper landscape",
            clearances="Keep the action between the corner leaves",
            placements={},
        )
        materials = {k: dict(fill=v) for k, v in COLORS.items()}
        materials["sun"].update(shade=COLORS["gold"])
        self.motion = dict(
            world=[1320, 740],
            nodes={},
            moves={},
            actions=[],
            shots=[shot()],
            style=dict(background=COLORS["paper"], grain=0.045, materials=materials),
        )
        self.add("sun", [665, 46, 150, 150], -5, "Sun disc", [oval("sun", 75, 75, 150, 150)], layer="far")
        self.add(
            "hills",
            [-190, 188, 1350, 450],
            -3,
            "Receding mountain ridges",
            [
                path("haze", "M0 160 Q270 -65 570 125 T1350 55 L1350 450 H0 Z"),
                path("mint", "M0 200 Q300 370 660 145 T1350 190 V450 H0 Z"),
                path("jade", "M0 170 Q320 70 620 245 T1350 165 V450 H0 Z"),
            ],
            layer="far",
        )
        self.add(
            "leaves",
            [-60, 400, 1080, 200],
            20,
            "Foreground leaves",
            [
                path("ink", "M0 20 Q120 50 140 170 Q70 160 0 20 M1080 38 Q960 60 910 170 Q1010 160 1080 38"),
                oval("pine", 175, 160, 205, 54, 24),
                oval("pine", 930, 148, 185, 54, -21),
                oval("jade", 80, 128, 130, 26, 47),
                oval("jade", 999, 150, 120, 24, -38),
            ],
            layer="near",
        )

    def add(self, name, box, z, design, parts, **rig):
        self.sets["objects"][name] = dict(job=design, design=design, support=rig.get("parent", "World plane"))
        self.layout["placements"][name] = dict(box=box, z=z)
        self.motion["nodes"][name] = dict(parts=parts, **rig)

    def step(
        self,
        key,
        subject,
        phase,
        start,
        end,
        action,
        move,
        marks=(),
        after=(),
        relation=None,
        *,
        intent=None,
        during=None,
        reference=None,
        expect=None,
    ):
        self.events["steps"].append(
            dict(id=key, subject=subject, phase=phase, start=start, end=end, action=action, after=list(after))
        )
        if intent:
            self.events["steps"][-1]["intent"] = intent
        if during:
            self.events["steps"][-1]["during"] = during
        self.routes[key] = dict(
            reference=relation["target"] if relation else reference,
            read=action,
            move=move,
            relation=relation,
            expect=expect,
        )
        self.motion["moves"][key] = move
        if marks:
            if subject not in self.sets["subjects"]:
                self.sets["subjects"].append(subject)
            self.motion["actions"].append(
                dict(
                    subject=subject,
                    start=start,
                    end=end,
                    cause=self.events["trigger"],
                    effect=action,
                    relation=relation,
                    landmarks=[dict(uv=[x, y], color=COLORS[m]) for x, y, m in marks],
                )
            )

    def inputs(self):
        # Editable drafts, never accepted reviews or an executable motion submission.
        design = {k: v for k, v in self.motion.items() if k not in {"style", "shots", "moves", "actions"}}
        design["sizes"] = {n: p["box"][2:] for n, p in self.layout["placements"].items()}
        style = self.motion["style"]
        palette = {style["background"]}
        for mat in style["materials"].values():
            palette.update(mat[k] for k in ("fill", "shade", "stroke") if mat.get(k))
        shots = self.motion.get("shots", [])
        policy = "manual" if shots else "auto"
        routes = {
            key: dict(route, reference=route["reference"] or self.reference)
            for key, route in self.routes.items()
        }
        proofs = {(a["subject"], a["start"], a["end"]): a["landmarks"] for a in self.motion["actions"]}
        marks = {
            step["id"]: proofs[k]
            for step in self.events["steps"]
            if (k := (step["subject"], step["start"], step["end"])) in proofs
        }
        return dict(
            plan=self.plan,
            scenes=dict(
                version="1.0",
                scenes=[
                    dict(
                        id=self.name,
                        type="animation",
                        start_seconds=0,
                        end_seconds=self.plan["duration_seconds"],
                        description=self.plan["request"],
                        shot_intent=self.plan["intent"],
                    )
                ],
            ),
            direction=dict(
                palette=sorted(palette),
                treatments={
                    self.name: dict(
                        narrative=self.layout["camera"] + ". " + self.events["trigger"],
                        camera=policy,
                        style=style,
                        required_angles=self.required_angles,
                    )
                },
                shape_language=self.shape_language,
                materials="Grained paper, enamel and brass",
                lighting="Honey sunlight from the upper right",
            ),
            events={self.name: self.events},
            sets={self.name: self.sets},
            art={self.name: design},
            layout={self.name: dict(self.layout, camera=policy, shots=shots)},
            staging={self.name: self.staging},
            choreography={self.name: routes},
            blocking={self.name: dict(marks=marks)},
        )


def lever():
    s = Study(
        "lever",
        "A small bird shares a beam with a heavy pear.",
        "The bird walks away from the fixed pin.",
        "The longer arm raises the pear.",
        "The pin stays put and the pear rides the same beam.",
        [
            (0.4, "pear", "Pear low"),
            (1, "bird", "Bird gathers its feet"),
            (3.4, "bird", "Bird reaches the end"),
            (4.6, "beam", "Right side drops"),
            (5.6, "pear", "Pear stays high"),
        ],
    )
    s.add(
        "stand",
        [388, 332, 184, 143],
        1,
        "Brass triangular fulcrum",
        [
            oval("pine", 92, 139, 310, 20),
            path("gold", "M0 140 L81 1 H103 L184 140 Z"),
            path("sun", "M0 140 L81 1 H97 L64 140 Z"),
        ],
    )
    s.add(
        "beam",
        [102, 318, 756, 36],
        3,
        "Long dark enamel plank with brass graduations",
        [rect("ink", 378, 18, 756, 36, 8), rect("pine", 378, 4, 750, 6, 3)]
        + [rect("sun", i * 27, 6, 2, 12 if i % 2 else 7) for i in range(1, 28)],
        angle=-8,
    )
    s.add(
        "pivot",
        [456, 312, 48, 48],
        7,
        "Fixed bearing",
        [oval("sun", 24, 24, 48, 48), oval("ink", 24, 24, 24, 24), oval("gold", 24, 24, 10, 10)],
    )
    s.add(
        "pear",
        [246, 144, 120, 174],
        4,
        "Wide vermilion fruit on the beam",
        [
            path("ink", "M60 45 Q68 25 53 1 L60 0 Q75 25 65 45 Z"),
            oval("pine", 85, 14, 55, 19, -21),
            path(
                "coral",
                "M60 31 C25 31 41 64 13 93 C-19 146 12 174 60 174 C115 174 139 137 106 94 C80 65 97 31 60 31 Z",
            ),
            oval("gold", 41, 75, 10, 31, 22),
            oval("clay", 94, 131, 17, 30, 21),
        ],
        pivot=[0.5, 1],
        parent="beam",
    )
    s.add(
        "bird",
        [504, 207, 126, 111],
        5,
        "Cobalt songbird with bright cheek",
        [
            path("blue", "M0 34 L50 49 L45 79 Z"),
            oval("blue", 68, 55, 86, 78),
            oval("blue", 90, 33, 63, 63),
            oval("cream", 90, 40, 48, 47),
            oval("ink", 99, 31, 13, 13),
            oval("white", 101, 29, 4, 4),
            path("gold", "M116 31 L132 36 L116 42 Z"),
        ],
        parent="beam",
        pivot=[0.5, 1],
    )
    s.add(
        "wing",
        [530, 255, 52, 29],
        6,
        "Wing opens to balance",
        [oval("ink", 26, 14, 52, 29, -18)],
        parent="bird",
        pivot=[0.9, 0.5],
    )
    for side, x in (("left", 555), ("right", 579)):
        s.add(
            side,
            [x, 286, 22, 32],
            4,
            "Alternating foot on the plank",
            [rect("ink", 10, 16, 5, 32), rect("ink", 14, 30, 16, 4)],
            parent="beam",
        )
        s.step(
            "plant_" + side,
            side,
            "secondary",
            1,
            2,
            "Swing and plant",
            dict(foot=side, delta=[212, 0], stride=3, hop=9),
        )
    s.step(
        "walk",
        "bird",
        "process",
        1,
        2,
        "Six rising steps lengthen the arm",
        dict(behavior="walk", delta=[212, 0], stride=6, hop=4, ease="linear"),
        [(0.51, 0.73, "blue")],
    )
    s.step(
        "tip",
        "beam",
        "reaction",
        2,
        3,
        "Beam rolls clockwise",
        dict(turn=16),
        [(0.12, 0.65, "ink"), (0.88, 0.65, "ink")],
        ["walk"],
    )
    s.step("balance", "wing", "secondary", 2, 3, "Wing lifts", dict(turn=45))
    s.step("rest", "wing", "settle", 3, 4, "Wing folds", dict(turn=-45, behavior="settle"), after=["balance"])
    s.reference = "pivot"
    return s


def apple():
    s = Study(
        "apple",
        "A reader sits under a loaded branch.",
        "A gust bends the stem until it lets go.",
        "The released apple hits the reader and bounces away.",
        "The impact precedes the recoil.",
        [
            (0.25, "branch", "Branch bent"),
            (1.2, "apple", "Stem lets go"),
            (2.2, "apple", "Apple meets crown"),
            (2.5, "head", "Reader recoils"),
            (3.6, "apple", "Apple hits grass"),
            (5.5, "head", "Reader looks up"),
        ],
    )
    s.add(
        "tree",
        [36, 0, 280, 540],
        0,
        "Forked trunk",
        [
            path("ink", "M10 540 Q140 290 63 0 H145 L190 90 L280 20 Q258 100 168 155 Q142 381 245 540 Z"),
            path("pine", "M55 540 Q160 338 101 0 H136 Q180 360 98 540 Z"),
        ],
    )
    s.add(
        "branch",
        [184, 59, 350, 48],
        2,
        "Flexible bough",
        [
            path("ink", "M0 0 Q170 31 350 0 L350 8 Q177 47 0 38 Z"),
            oval("jade", 145, 5, 102, 36, -24),
            oval("pine", 223, 10, 110, 42, 23),
            oval("jade", 334, -6, 94, 28, -33),
        ],
        pivot=[0, 0.5],
        angle=-3,
    )
    s.add(
        "apple",
        [448, 75, 64, 64],
        3,
        "Heavy red apple with bent stem",
        [
            rect("ink", 32, 6, 5, 18),
            oval("jade", 46, 1, 28, 12, -24),
            oval("coral", 23, 36, 46, 55, -11),
            oval("coral", 41, 36, 46, 55, 11),
            oval("cream", 15, 25, 8, 13, 20),
        ],
        parent="branch",
        release=1,
        upright=True,
    )
    s.add(
        "body",
        [390, 352, 182, 165],
        3,
        "Reader in a blue coat",
        [path("blue", "M0 165 Q0 0 84 0 Q174 0 182 165 Z"), rect("ink", 91, 156, 260, 18, 9)],
    )
    s.add(
        "head",
        [421, 241, 118, 134],
        4,
        "Cropped hair framing a round face",
        [
            oval("gold", 59, 69, 116, 126),
            oval("ink", 59, 35, 118, 70),
            oval("ink", 20, 60, 32, 66),
            oval("clay", 94, 93, 21, 11),
            oval("ink", 84, 77, 9, 15),
            oval("gold", 21, 85, 25, 29),
        ],
    )
    s.add(
        "book",
        [470, 410, 156, 93],
        6,
        "Open book",
        [
            path("cream", "M0 0 L74 16 L156 0 L144 70 L74 89 L9 67 Z"),
            path("coral", "M0 10 L74 24 L156 10 L144 73 L74 93 L9 72 Z"),
            rect("clay", 74, 57, 5, 68),
        ],
    )
    s.step("bend", "branch", "anticipation", 0, 1, "Branch bends", dict(turn=3))
    s.step(
        "drop",
        "apple",
        "process",
        1,
        2,
        "Vertical free fall",
        dict(delta=[0, 102], behavior="fall"),
        [(0.5, 0.63, "coral")],
        relation=dict(
            kind="contact", target="head", anchor=[0.5, 1], target_anchor=[0.5, 0], target_color=COLORS["ink"]
        ),
    )
    s.step(
        "recoil",
        "head",
        "reaction",
        2,
        3,
        "Head dips under the impact",
        dict(delta=[0, 30], squash=0.1),
        [(0.5, 0.26, "ink"), (94 / 118, 93 / 134, "clay")],
        ["drop"],
    )
    s.step(
        "bounce",
        "apple",
        "secondary",
        2,
        4,
        "Fruit springs away",
        dict(delta=[247, 203], via=[166, -300], turn=290, ease="linear"),
        after=["drop"],
    )
    s.step("release", "branch", "secondary", 1, 2, "Branch springs back", dict(turn=-6, behavior="settle"))
    s.step("jolt", "book", "secondary", 2, 3, "Pages tilt", dict(turn=14))
    s.step(
        "look",
        "head",
        "settle",
        3,
        5,
        "Turn towards the branch",
        dict(delta=[-5, -34], turn=-24, ease="back"),
    )
    s.step(
        "roll",
        "apple",
        "settle",
        4,
        5,
        "Small rolling bounce",
        dict(delta=[77, 0], turn=128, hop=15, stride=2, ease="out"),
    )
    s.motion["shots"] = [
        shot(),
        shot(1, target="apple", offset=[0, 110], zoom=1.12, blend=0.65, lag=0.16),
        shot(2, center=[490, 268], blend=0.65, shake=4),
    ]
    s.reference = "tree"
    return s


def water():
    s = Study(
        "water",
        "A sunny lake feeds a drifting cloud.",
        "Moisture rises and condenses in the cooler air.",
        "Rain returns water to the lake.",
        "The lake remains beneath the cloud.",
        [
            (0.4, "vapor", "Warm mist leaves the lake"),
            (2.4, "cloud", "Mist gathers"),
            (3.2, "drop", "Cloud releases rain"),
            (4.6, "drop", "Rain meets lake"),
            (5.7, "ripples", "Waves spread"),
        ],
    )
    s.motion["style"]["background"] = "#F1C88D"
    s.add(
        "lake",
        [-90, 378, 1140, 220],
        0,
        "Layered reflective water",
        [
            rect("sea", 570, 110, 1140, 220),
            oval("blue", 370, 195, 1370, 228),
            rect("sky", 321, 43, 283, 5, 3),
            rect("sky", 760, 70, 216, 5, 3),
        ],
    )
    s.add(
        "vapor",
        [285, 314, 40, 51],
        2,
        "Pale rising vapor",
        [oval("white", 20, 28, 38, 44), oval("white", 5, 2, 12, 12)],
    )
    s.add(
        "cloud",
        [376, 82, 216, 93],
        3,
        "Gathering cloud",
        [
            oval("white", 58, 61, 111, 68),
            oval("white", 109, 45, 100, 90),
            oval("white", 170, 60, 95, 70),
            rect("white", 113, 75, 140, 39, 15),
        ],
    )
    s.add(
        "drop",
        [570, 146, 36, 46],
        4,
        "Blue raindrop",
        [path("blue", "M18 0 Q36 19 36 28 A18 18 0 1 1 0 28 Q0 18 18 0 Z")],
        opacity=0,
    )
    s.add("ripples", [571, 389, 34, 9], 6, "Bright water rings", [oval("sky", 17, 4, 34, 8)])
    s.step(
        "evaporate",
        "vapor",
        "process",
        0,
        1,
        "Arc upward",
        dict(delta=[126, -204], via=[-52, -139]),
        [(0.5, 0.56, "white")],
    )
    s.step(
        "drift",
        "cloud",
        "reaction",
        1,
        2,
        "Cloud grows and drifts",
        dict(delta=[94, 0], scale=1.22),
        [(0.89, 0.58, "white")],
        ["evaporate"],
    )
    s.step("condense", "drop", "secondary", 1, 2, "Droplet forms", dict(fade=1))
    s.step("dissolve", "vapor", "secondary", 1, 2, "Mist blends into cloud", dict(fade=-1))
    s.step(
        "rain",
        "drop",
        "process",
        2,
        3,
        "Water falls",
        dict(delta=[0, 209], behavior="fall"),
        [(0.5, 0.6, "blue")],
        ["drift"],
    )
    s.step(
        "spread",
        "ripples",
        "reaction",
        3,
        4,
        "Wave expands",
        dict(scale=5.2, ease="out"),
        [(0.9, 0.5, "sky")],
        ["rain"],
    )
    s.step("merge", "drop", "secondary", 3, 4, "Merge into lake", dict(fade=-1))
    for i in range(8):
        name = f"mist{i}"
        s.add(name, [218 + i * 19, 344 - i % 3 * 24, 11, 11], 1, "Spray", [oval("cream", 5, 5, 10, 10)])
        s.step(
            name,
            name,
            "secondary",
            0,
            1,
            "Rise",
            dict(delta=[186 - i * 12, -214], via=[-32, -156], scale=1.6),
        )
        name = f"rain{i}"
        s.add(
            name,
            [454 + i * 29, 142 + i % 2 * 8, 9, 19],
            1,
            "Fine rain",
            [oval("sea", 4, 9, 8, 18)],
            opacity=0,
        )
        s.step(f"form{i}", name, "secondary", 1, 2, "Condense", dict(fade=1))
        s.step(f"absorb{i}", name, "secondary", 3, 4, "Return", dict(fade=-1))
        s.step(f"clear{i}", f"mist{i}", "secondary", 1, 2, "Dissolve", dict(fade=-1))
        s.step(name, name, "secondary", 2, 3, "Fall", dict(delta=[0, 252 + i % 3 * 18], behavior="fall"))
    s.motion["shots"] = [shot(), shot(1, center=[539, 246], zoom=1.06, blend=0.7), shot(3, blend=0.8)]
    s.reference = "lake"
    return s


def descent():
    """A detachable survey pod. No captions or camera cuts hide the handoff."""
    s = Study(
        "descent",
        "An airborne carrier brings a survey pod over a valley.",
        "The coupler opens and the carrier pulls up.",
        "The pod corrects its course, brakes and plants both feet on the pad.",
        "No lateral jump at release. The feet stop at the deck as the wash dissipates.",
        [
            (0, "carrier", "Transport"),
            (0.8, "pod", "Release latch"),
            (1.8, "pod", "Shared momentum gives way to free fall"),
            (3.3, "pod", "Side jet corrects the drift"),
            (4.05, "pod", "Legs lock while descending"),
            (4.8, "pod", "Feet reach the pad"),
            (5.75, "pod", "Dust clears"),
        ],
    )
    s.motion["style"].update(background=COLORS["sky"], grain=0.025)
    s.motion["style"]["materials"]["air"] = dict(fill="#62B6CE", shade="#FDE9BF")
    s.add(
        "air",
        [-320, -240, 1600, 1020],
        -10,
        "Full bleed sky",
        [rect("air", 800, 510, 1600, 1020)],
        layer="far",
    )
    s.motion["cover"] = "air"
    for i, (x, y) in enumerate([(64, 118), (513, 150), (780, 243)]):
        s.add(
            f"cloud{i}",
            [x, y, 160, 50],
            -4,
            "Ribbons of mist",
            [
                rect("white", 80, 37, 160, 19, 10),
                oval("white", 63, 25, 57, 45),
                oval("white", 98, 31, 42, 28),
            ],
            opacity=0.58,
            layer="far",
        )
    s.add(
        "tower",
        [411, 497, 186, 84],
        0,
        "Two braced concrete pylons",
        [rect("pine", x, 42, 36, 84) for x in (18, 168)]
        + [rect("jade", x, 42, 15, 84) for x in (11, 161)]
        + [path("ink", "M24 0 H52 L162 68 V82 L136 74 Z M162 0 H134 L24 68 V82 L50 74 Z")],
    )
    s.add(
        "deck",
        [384, 452, 240, 66],
        1,
        "Striped landing deck",
        [
            rect("ink", 120, 28, 220, 52, 12),
            rect("pine", 120, 27, 198, 24, 5),
            rect("gold", 120, 7, 240, 14, 4),
            rect("cream", 120, 5, 98, 10, 3),
        ]
        + [rect("gold", 35 + i * 17, 29, 7, 6, 2) for i in range(11)],
    )
    s.add(
        "carrier",
        [164, 13, 212, 28],
        4,
        "Twin fan carrier and magnetic coupler",
        [
            rect("ink", 106, 13, 174, 10, 4),
            rect("ink", 106, 21, 32, 14, 4),
            rect("coral", 106, 10, 92, 21, 9),
            rect("cream", 106, 10, 35, 5, 2),
        ]
        + [rect("ink", x, 11, 52, 19, 9) for x in (26, 186)]
        + [rect("sky", x, 10, 39, 6, 3) for x in (26, 186)],
        velocity=[80, 40],
    )
    s.add(
        "pod",
        [222, 41, 96, 84],
        8,
        "Pressure shell, viewport and nozzle",
        [
            rect("ink", 48, 8, 20, 16, 3),
            rect("ink", 48, 56, 24, 15, 3),
            rect("ink", 48, 33, 66, 54, 21),
            rect("cream", 48, 32, 60, 48, 18),
            rect("coral", 48, 43, 62, 15, 6),
            oval("ink", 48, 30, 37, 37),
            oval("blue", 48, 30, 25, 25),
            oval("sky", 44, 25, 7, 7),
            rect("gold", 24, 43, 8, 6, 2),
            rect("gold", 72, 43, 8, 6, 2),
        ],
        parent="carrier",
        release=1,
        pivot=[0.125, 1],
        ground=452,
        supports={"port": [0.2, 1], "starboard": [0.8, 1]},
        gravity=60,
    )
    # The window rim, feet and coupler use the same enamel.
    mark = [(0.5, 15 / 84, "ink")]
    s.step(
        "drop",
        "pod",
        "process",
        1,
        2,
        "Separate in free fall",
        {},
        mark,
        intent="separate",
        relation=dict(
            kind="separate",
            target="carrier",
            anchor=[0.5, 0],
            target_anchor=[0.5, 1],
            target_color=COLORS["ink"],
        ),
    )
    s.step(
        "lift",
        "carrier",
        "secondary",
        1,
        2,
        "Pull up",
        dict(acceleration=[0, -120]),
        intent="steer",
        during="drop",
    )
    s.step(
        "correct",
        "pod",
        "reaction",
        2,
        3,
        "Cancel lateral drift",
        dict(end_velocity=[20, 100]),
        mark,
        ["drop"],
        intent="steer",
    )
    s.step(
        "slow",
        "pod",
        "process",
        3,
        4,
        "Throttle up for braking",
        dict(end_velocity=[10, 50]),
        mark,
        ["correct"],
        intent="brake",
    )
    s.step(
        "land",
        "pod",
        "reaction",
        4,
        5,
        "Settle onto the deck",
        dict(end_velocity=[0, 0]),
        mark,
        ["slow"],
        intent="touchdown",
        relation=dict(
            kind="contact",
            target="deck",
            anchor=[0.125, 1],
            target_anchor=[0.35, 0],
            target_color=COLORS["cream"],
        ),
    )
    for side, sign in (("port", -1), ("starboard", 1)):
        x = 270 + sign * 24
        s.add(
            side,
            [x - 20, 91, 40, 34],
            6,
            "Hinged landing strut",
            [
                rect("ink", 20, 15, 7, 32, 3),
                rect("gold", 20, 15, 3, 12, 1),
                rect("ink", 20 + sign * 12, 31, 18, 6, 2),
                path("ink", f"M17 26 L{20 + sign * 12} 28 V34 L17 31 Z"),
            ],
            parent="pod",
            pivot=[0.5, 0],
            angle=-sign * 157,
            limits=[-157, 157],
        )
        s.step(
            side, side, "secondary", 3, 4, "Swing to mechanical stop", dict(turn=sign * 157), during="slow"
        )
        s.add(
            side + "_wash",
            [504 + sign * 50 - 70, 428, 140, 30],
            5,
            "Dust blown over the deck",
            [oval("cream", 70, 16, 136, 19), oval("cream", 46, 13, 50, 26)],
            pivot=[0.5, 1],
            opacity=0.65,
            response=dict(source="pod", signal="proximity", full=56, decay=0.25),
        )
        s.step(
            side + "_dust",
            side + "_wash",
            "secondary",
            4,
            6,
            "Drift outward",
            dict(delta=[sign * 110, -8], ease="out"),
        )
    s.add(
        "jet",
        [258, 103, 24, 19],
        7,
        "Vectoring nozzle plume",
        [path("coral", "M0 0 H24 Q20 13 12 19 Q4 13 0 0"), path("sun", "M4 0 H20 Q17 10 12 16 Q7 10 4 0")],
        parent="pod",
        pivot=[0.5, 0],
        response=dict(source="pod", signal="exhaust", full=128, flutter=0.12),
    )
    s.motion["shots"] = [
        shot(center=[466, 270], keep=["carrier", "pod"]),
        shot(
            2,
            center=[504, 353],
            zoom=1.4,
            blend=2.5,
            keep=["pod", "deck"],
            focus_blur={"far": [0, 4]},
        ),
    ]
    s.reference = "deck"
    return s


def capture():
    """One continuous world, no captions, cuts chosen from the event questions."""
    s = Study(
        "capture",
        "A returning booster approaches a moving offshore rig.",
        "The hook takes the line and the suspension starts paying out.",
        "The load comes to rest above the deck while the ship keeps moving.",
        "The contact point stays on the cable from the catch onward.",
        [
            (0, "load", "Locate the moving deck"),
            (2.4, "load", "Look up beneath the incoming stage"),
            (5, "load", "Read the offset against the capture span"),
            (7, "load", "Close the remaining gap"),
            (8.5, "load", "Watch the hook approach the wire"),
            (10, "load", "First contact"),
            (11.45, "load", "Start of recovery after peak deflection"),
            (13.55, "load", "Damped recoil"),
            (15.8, "load", "The platform and load move together"),
        ],
    )
    s.plan.update(duration_seconds=16, audience="Viewers learning about tension and damping")
    s.sets.update(objects={}, world="A tidal channel at sunrise. Near and far gantries span a moving barge.")
    s.layout.update(
        placements={},
        camera="Orbit the same support and load at each change of question",
        clearances="The hook remains visible against open sky at capture",
    )
    s.motion.update(nodes={}, shots=[], world=[1300, 760])
    mats = s.motion["style"]["materials"]
    for k, v in dict(
        deep="#102B40",
        slate="#224863",
        fog="#86ACBB",
        hull="#16374B",
        red="#EE543B",
        foam="#C4E2DC",
        metal="#DFE9E8",
        navy="#0D2136",
        steel="#4B7186",
        brass="#FAB13A",
        orange="#EB702E",
        turquoise="#21ABAE",
    ).items():
        mats[k] = dict(fill=v)
    mats["dawn"] = dict(fill="#07598D", shade="#FFCE93")
    s.motion["style"].update(background="#275675", grain=0.026)
    s.add(
        "sky", [-950, -400, 2850, 1350], -22, "Full sky", [rect("dawn", 1425, 675, 2850, 1350)], layer="far"
    )
    s.motion["cover"] = "sky"
    s.add(
        "sun",
        [673, 90, 136, 136],
        -20,
        "Low sun",
        [oval("sun", 68, 68, 136, 136), oval("cream", 68, 68, 125, 125)],
        layer="far",
    )
    for i in range(5):
        s.add(
            f"vapor{i}",
            [60 + 184 * i, 93 + (i * 93) % 186, 160, 15],
            -15,
            "Wind shears",
            [oval("cream", 80, 8, 155, 9), oval("cream", 44, 0, 66, 8)],
            opacity=0.27,
            layer="far",
        )

    def box(m, x, y, w, h, d, z=0, **kw):
        return dict(kind="rect", material=m, position=[x, y], size=[w, h], thickness=d, offset_z=z, **kw)

    def tube(m, x, y, w, h, **kw):
        return dict(kind="cylinder", material=m, position=[x, y], size=[w, h], thickness=w, **kw)

    ocean = [box("pine", 480, 22, 2700, 40, 1500, -450)]
    for i in range(80):
        ocean.append(
            box(
                ("jade", "turquoise", "foam", "sea")[i % 4],
                (i * 131) % 1720 - 380,
                0,
                18 + (37 * i) % 115,
                1,
                3 + (i % 5),
                -720 + (i * 109) % 1000,
                opacity=0.5,
            )
        )
    s.add(
        "sea", [0, 476, 960, 45], -8, "Sea and glints", ocean, depth=0, sway=dict(period=5, rise=7, drift=18)
    )
    s.add(
        "ship",
        [108, 415, 744, 70],
        2,
        "Barge with braced deck",
        [
            box("navy", 372, 32, 693, 54, 220),
            box("red", 372, 55, 674, 9, 218),
            box("slate", 372, 14, 744, 17, 244),
            box("fog", 372, 5, 745, 6, 246),
            box("brass", 372, 7, 735, 5, 4, 125),
            box("deep", 372, -2, 194, 10, 144),
            box("orange", 372, -6, 145, 6, 96),
            box("metal", 57, -17, 73, 36, 65, -45),
            box("deep", 57, -23, 79, 12, 70, -45),
            box("turquoise", 57, -23, 66, 6, 2, -9),
            box("navy", 57, -34, 85, 6, 73, -45),
        ]
        + [box("slate", x, -1, 4, 5, 218) for x in (111, 130, 614, 633)]
        + [box("metal", 191 + i * 36, -2, 21, 3, 6, z) for i in range(11) for z in (-88, 88)]
        + [box("fog", 29 + i * 32, 33, 14, 6, 3, 111) for i in range(22)],
        depth=0,
        sway=dict(period=5, rise=7, drift=10, roll=0.6),
    )
    for side, x in (("west", 205), ("east", 755)):
        for row, z in (("rear", -93), ("front", 93)):
            s.add(
                side + row,
                [x - 13, 94, 26, 325],
                4 if z > 0 else 0,
                "Trussed gantry",
                [
                    box("slate", 13, 161, 26, 323, 26),
                    box("metal", 17, 161, 14, 318, 9, 15),
                    box("brass", 13, 14, 34, 28, 36),
                    box("red", 13, -5, 12, 10, 10),
                    box("navy", 13, 308, 49, 34, 54),
                ]
                + [box("deep", 13, 52 + 46 * i, 29, 6, 29) for i in range(6)],
                parent="ship",
                depth=z,
            )
        s.add(
            side,
            [x - 16, 188, 32, 30],
            6,
            "Sheave and cross rail",
            [
                box("slate", 16, 15, 30, 24, 243),
                box("orange", 16, 15, 35, 26, 9, 124),
                box("gold", 16, 15, 14, 14, 6, 130),
            ],
            parent="ship",
            depth=0,
        )
        s.add(
            side + "bridge",
            [x - 16, 86, 32, 22],
            6,
            "Gantry cap",
            [box("metal", 16, 11, 35, 22, 245), box("red", 16, 14, 37, 6, 247)],
            parent="ship",
            depth=0,
        )
    s.add(
        "line",
        [205, 189, 550, 70],
        7,
        "Load bearing cable",
        [box("sun", 275, 10, 550, 6, 1)],
        depth=0,
        cable=dict(left="west", right="east", load="load", sag=11, width=5, grip=42, offset_z=-32),
    )
    s.add(
        "foreline",
        [205, 189, 550, 70],
        9,
        "Forward strand",
        [box("gold", 275, 10, 550, 4, 1)],
        depth=0,
        cable=dict(left="west", right="east", load="load", sag=11, width=3, grip=42, offset_z=32),
    )
    s.add(
        "load",
        [201.8, 8, 100, 180],
        8,
        "Returning stage with opposed grapples",
        [
            tube("deep", 50, 156, 48, 16),
            tube("steel", 50, 169, 28, 19, taper=0.68),
            tube("navy", 50, 178, 31, 6),
            tube("metal", 50, 40, 51, 26),
            tube("metal", 50, 96, 51, 58),
            tube("metal", 50, 147, 51, 11),
            tube("navy", 50, 7, 53, 14),
            tube("slate", 50, 17, 53, 7),
            tube("orange", 50, 24, 53, 7),
            tube("red", 50, 60, 52, 15),
            tube("steel", 50, 127, 52, 4),
            tube("slate", 50, 136, 52, 11),
            box("navy", 50, 59, 15, 9, 2, 26),
            box("gold", 50, 59, 8, 4, 1, 28),
            box("ink", 50, 92, 8, 36, 1, 26),
            box("sky", 50, 85, 4, 16, 2, 27),
            box("slate", 50, 35, 92, 6, 8, -2),
            box("metal", 50, 36, 34, 16, 3, 26),
        ]
        + [box("brass", 50 + sign * 42, 34, 9, 6, 81, 0) for sign in (-1, 1)]
        + [box("brass", 50 + sign * 42, 39, 9, 15, 10, z) for sign in (-1, 1) for z in (-36, 0, 36)],
        depth=0,
        pivot=[0.5, 0.2],
        velocity=[20, 8.5],
        suspension=dict(support="ship", contact=5, drop=24, frequency=0.32, damping=1.55),
    )
    # Continuous horizontal correction over ten seconds. Accelerate down in the last three.
    mark = [(0.92, 39 / 180, "gold")]
    for key, i, j, phase, intent, velocity, cause in (
        ("establish", 0, 1, "process", "steer", [24, 8.5], None),
        ("close", 1, 2, "reaction", "steer", [29, 8.5], "establish"),
        ("align", 2, 3, "process", "steer", [31, 8.5], "close"),
        ("approach", 3, 4, "reaction", "steer", [15.5, 8.5 + 85 / 3], "align"),
        ("meet", 4, 5, "process", "steer", [0, 8.5 + 170 / 3], "approach"),
        ("flex", 5, 6, "reaction", None, None, "meet"),
        ("damp", 6, 7, "reaction", None, None, "flex"),
        ("ride", 7, 8, "settle", None, None, "damp"),
    ):
        s.step(
            key,
            "load",
            phase,
            i,
            j,
            s.staging["beats"][j]["action"],
            dict(end_velocity=velocity) if velocity else {},
            mark if phase != "settle" else (),
            [cause] if cause else [],
            intent=intent,
        )
    s.reference = "ship"
    return s


def transfer():
    """A motorized parcel traverses two perpendicular rails and pushes a plunger."""
    s = Study(
        "transfer",
        "A vermilion parcel waits behind a scanner on the sorting line.",
        "The depth shuttle feeds the parcel onto a transverse belt that pushes the blue plunger.",
        "The compressed switch raises the amber dispatch flag.",
        "The parcel stays on the rails. The flag moves only once the plunger bottoms out.",
        [
            (0, "parcel", "Approach from behind the arch"),
            (2.2, "parcel", "Stop at the junction"),
            (3.6, "parcel", "Touch the switch"),
            (4.3, "plunger", "Bottom out in the socket"),
            (5.6, "flag", "Raise the dispatch signal"),
        ],
    )
    s.sets.update(objects={}, world="A mint enamel sorting station on two perpendicular tracks")
    s.shape_language = "Boxy silhouettes, parallel rail lines and contrasting inset panels"
    s.required_angles = ["high", "level", "low"]
    s.layout.update(
        placements={},
        camera="Overhead route, level contact, low reveal",
        clearances="Leave the front of the junction clear and headroom for the signal",
    )
    s.motion.update(
        nodes={},
        depth_range=[-550, 550],
        shots=[
            dict(
                shot(pitch=32, yaw=-18, zoom=0.91, center=[562, 301]),
                framing="High three-quarter view down both rails",
                purpose="Read depth and the right turn",
            ),
            dict(
                shot(1, center=[562, 278], distance=5000, aim_depth=165, zoom=1.22),
                framing="Level side view of the cross belt",
                purpose="See both surfaces through compression",
            ),
            dict(
                shot(3, pitch=-14, yaw=-15, center=[568, 199], aim_depth=165, zoom=1.27),
                framing="Low angle on the signal housing",
                purpose="Follow the flag up",
            ),
        ],
    )
    s.motion["style"].update(background="#D3EFE4", grain=0.026)
    s.reference = "track"

    def box(m, x, y, w, h, d, z=0):
        return dict(kind="rect", material=m, position=[x, y], size=[w, h], thickness=d, offset_z=z)

    s.add(
        "track",
        [170, 350, 650, 55],
        0,
        "L-shaped guide bed with yellow safety lines",
        [
            box("pine", 166, 25, 218, 50, 570, -212),
            box("jade", 166, 5, 214, 8, 570, -212),
            box("ink", 325, 28, 650, 56, 188, 165),
            box("pine", 325, 8, 650, 16, 188, 165),
            box("sun", 325, 21, 650, 6, 2, 260),
            *[box("ink", x, 0, 9, 4, 566, -212) for x in (126, 206)],
            *[box("jade", i * 31 + 15, 0, 14, 3, 166, 165) for i in range(20)],
            *[box("pine", x, 95, 56, 84, 126, 165) for x in (59, 585)],
        ],
        depth=0,
    )
    s.add(
        "scanner",
        [198, 125, 276, 225],
        1,
        "Safety arch with three warm sensor lights",
        [
            *[box("pine", x, 116, 27, 218, 47) for x in (16, 260)],
            *[box("jade", x, 111, 15, 208, 6, 25) for x in (16, 260)],
            box("ink", 138, 18, 278, 36, 62),
            box("jade", 138, 13, 278, 23, 62),
            *[box("sun", x, 14, 13, 7, 3, 32) for x in (112, 138, 164)],
        ],
        depth=-95,
    )
    s.add(
        "parcel",
        [276, 230, 120, 120],
        9,
        "Red parcel with cream tape and two tracking notches",
        [
            box("coral", 60, 60, 120, 120, 112),
            box("cream", 40, 60, 16, 121, 113),
            box("clay", 60, 113, 120, 12, 113),
            box("ink", 93, 22, 26, 12, 2, 57),
            box("sun", 93, 22, 17, 5, 2, 59),
        ],
        depth=-360,
    )
    s.add(
        "socket",
        [665, 226, 105, 124],
        3,
        "Signal housing",
        [
            box("ink", 52, 62, 104, 124, 138),
            box("pine", 52, 51, 96, 92, 140),
            *[box("mint", 52, y, 44, 5, 2, 71) for y in (39, 54, 69)],
        ],
        depth=165,
    )
    s.add(
        "plunger",
        [577, 255, 34, 70],
        4,
        "Blue switch and retractable shaft",
        [box("blue", 17, 35, 34, 70, 76), box("sea", 65, 35, 62, 29, 35)],
        depth=165,
    )
    s.add(
        "flag",
        [682, 173, 70, 46],
        5,
        "Brass signal on a telescopic stem",
        [
            box("ink", 35, 115, 12, 150, 20),
            box("gold", 35, 23, 70, 46, 35),
            box("sun", 35, 23, 57, 30, 37),
            box("cream", 35, 23, 36, 8, 39),
        ],
        depth=165,
    )
    mark = [(0.66, 0.5, "coral")]
    s.step(
        "feed",
        "parcel",
        "process",
        0,
        1,
        "Pass under the arch onto the cross belt",
        dict(depth_delta=525),
        [(0.72, 0.8, "coral")],
        reference="scanner",
        expect="forward",
    )
    s.step(
        "press",
        "parcel",
        "process",
        1,
        2,
        "Close the gap on the blue pad",
        dict(delta=[181, 0]),
        mark,
        ["feed"],
        dict(
            kind="contact",
            target="plunger",
            anchor=[1, 0.5],
            target_anchor=[0, 0.5],
            target_color=COLORS["blue"],
            after="attach_target",
        ),
        expect="closer",
    )
    s.step(
        "drive", "parcel", "secondary", 2, 3, "Advance the final stroke", dict(delta=[54, 0]), after=["press"]
    )
    s.step(
        "compress",
        "plunger",
        "reaction",
        2,
        3,
        "Slide the moving switch into the socket",
        {},
        [(0.72, 0.5, "blue")],
        ["press"],
        reference="socket",
        expect="right",
    )
    s.step(
        "signal",
        "flag",
        "reaction",
        3,
        4,
        "Lift the amber flag clear of the socket",
        dict(delta=[0, -103], behavior="settle"),
        [(0.2, 0.65, "sun")],
        ["compress"],
        reference="socket",
        expect="up",
    )
    return s


def impact():
    """One launch impulse. Every subsequent motion comes from the contacts."""
    s = Study(
        "impact",
        "A brass ball faces a row of five enamel tiles.",
        "One push sends the ball rolling into the first tile.",
        "The last tile falls as the wave reaches the end of the plinth.",
        "Each tile must wait for its neighbour to strike it.",
        [
            (0.15, "ball", "See the gap before launch"),
            (0.55, "ball", "Close the gap"),
            (1.23, "tile1", "Start the first fall"),
            (1.75, "tile3", "Pass the impact along the row"),
            (2.82, "tile5", "Catch the last block tipping"),
            (3.75, "tile5", "Let the line come to rest"),
        ],
    )
    s.plan["duration_seconds"] = 4
    s.sets.update(objects={}, world="A lacquered blue plinth in a dark photographic studio")
    s.layout.update(
        placements={},
        camera="Establish the ball, hold the collision and follow the falling wave",
        clearances="Keep the top and floor contacts in view",
    )
    s.shape_language = "Brass inlays on rounded enamel and brushed steel"
    s.motion.update(
        nodes={},
        depth_range=[-450, 450],
        physics=dict(gravity=[0, 620, 0], hz=120),
        shots=[
            shot(center=[452, 302], pitch=15, yaw=-17, zoom=1.02, end_zoom=1.08),
            shot(1, center=[393, 320], pitch=3, yaw=12, zoom=1.55, end_zoom=1.36, match_cut=False),
            shot(3, center=[586, 342], pitch=27, yaw=-22, zoom=1.16, end_zoom=1.04, match_cut=False),
        ],
    )
    s.motion["style"] = dict(
        background="#111D31",
        materials={
            "brass": dict(fill="#FFB344", pbr=dict(metallic=0.92, roughness=0.18, clearcoat=0.25)),
            "porcelain": dict(fill="#FFEBCC", pbr=dict(roughness=0.28, clearcoat=0.6)),
            "orange": dict(fill="#E34523", pbr=dict(roughness=0.28, clearcoat=0.68)),
            "lagoon": dict(fill="#10908B", pbr=dict(metallic=0.25, roughness=0.28, clearcoat=0.6)),
            "base": dict(fill="#202E4B", pbr=dict(metallic=0.35, roughness=0.5)),
            "deck": dict(fill="#375575", pbr=dict(metallic=0.15, roughness=0.65)),
        },
        lighting=dict(
            exposure=1,
            environment_strength=0.68,
            lights=[
                dict(
                    position=[-350, -820, 540],
                    target=[440, 360, 0],
                    shadows=True,
                    intensity=2.5,
                    color="#FFF1D9",
                ),
                dict(position=[1080, -320, -450], target=[540, 400, 0], intensity=1.8, color="#B5DFFF"),
            ],
        ),
    )

    def box(material, x, y, w, h, d, z=0):
        return dict(kind="rect", material=material, position=[x, y], size=[w, h], thickness=d, offset_z=z)

    s.add(
        "plinth",
        [20, 400, 920, 56],
        0,
        "Blackened steel with a gold pinstripe",
        [
            box("base", 460, 32, 920, 48, 305),
            box("deck", 460, 5, 922, 10, 307),
            box("brass", 460, 18, 920, 3, 306),
            box("base", 460, 60, 854, 12, 275),
            *[box("brass", x, 0, 5, 1, 22, 115) for x in range(52, 880, 43)],
        ],
        depth=0,
        body=dict(mode="fixed", colliders=[dict(size=[920, 56, 305])]),
    )
    s.add(
        "ball",
        [68, 284, 116, 116],
        2,
        "Polished brass striker",
        [dict(kind="sphere", material="brass", position=[58, 58], thickness=116)],
        depth=0,
        body=dict(shape="ball", mass=2.2, friction=0.45, restitution=0.12),
    )
    for i, material in enumerate(["orange", "porcelain", "lagoon", "porcelain", "orange"]):
        parts = [box(material, 14, 81, 28, 162, 88), box("brass", 14, 81, 29, 3, 89)]
        for j in range(i + 1):
            parts.append(box("brass", 14, 18 + j * 11, 9, 5, 1, 44.3))
        s.add(
            f"tile{i + 1}",
            [350 + i * 87, 238, 28, 162],
            i + 3,
            f"Enamel tile with {i + 1} brass marks",
            parts,
            depth=0,
            body=dict(mass=0.9, friction=0.7, restitution=0.06, colliders=[dict(size=[28, 162, 88])]),
        )
    mark = [(0.5, 0.5, "gold")]
    s.step(
        "launch",
        "ball",
        "process",
        0,
        1,
        "Roll the brass ball towards the row",
        dict(impulse=dict(vector=[520, 0, 0], offset=[0, -23, 0])),
        mark,
        reference="plinth",
        expect="right",
    )
    s.step(
        "strike",
        "tile1",
        "reaction",
        1,
        2,
        "Tip the leading tile on impact",
        dict(impact_with="ball"),
        mark,
        after=["launch"],
        reference="plinth",
        expect="right",
    )
    s.step(
        "relay",
        "tile3",
        "reaction",
        2,
        3,
        "Carry the impulse across the centre",
        dict(impact_with="tile2"),
        mark,
        after=["strike"],
        reference="plinth",
        expect="right",
    )
    s.step(
        "finish",
        "tile5",
        "reaction",
        3,
        5,
        "Topple the last tile onto the plinth",
        dict(impact_with="tile4"),
        mark,
        after=["relay"],
        reference="plinth",
        expect="down",
    )
    return s


def backend_inputs(study, runtime):
    from lib.production_plan import ANIMATION_TOOLS

    inputs = study.inputs()
    inputs["plan"]["runtime"] = runtime
    inputs["plan"]["steps"][-1]["tools"] = [ANIMATION_TOOLS[runtime]]
    return inputs


STUDIES = {study.__name__: study for study in (lever, apple, water, descent, capture, transfer, impact)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("study", choices=STUDIES)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--runtime", choices=("pixijs",), default="pixijs")
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=False)
    from lib.direct_scene import single_design
    data = backend_inputs(STUDIES[args.study](), args.runtime)
    scene = data["scenes"]["scenes"][0]
    film = dict(production=data["plan"], direction=data["direction"]["shape_language"], scenes=[
        dict(id=scene["id"], duration=scene["end_seconds"], script=scene["description"], shot=scene["shot_intent"])
    ])
    for name, payload in (("film", film), ("design", single_design(data))):
        (args.folder / f"{name}.yaml").write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf8")
