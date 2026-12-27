"""Small Python interface for authoring a scene with no duplicated object or event tables."""

from copy import deepcopy


class SceneBuilder:
    def __init__(
        self,
        key,
        *,
        world,
        size,
        initial,
        trigger,
        result,
        continuity,
        style,
        framing,
        shapes,
        materials,
        lighting,
        **art,
    ):
        self.id = key
        self.framing = framing
        self.shapes = shapes
        self.materials = materials
        self.lighting = lighting
        self.style = style
        self.objects = {}
        self.world = world
        self.art = dict(world=size, nodes={}, sizes={}, **art)
        self.placements = {}
        self.events = dict(initial=initial, trigger=trigger, result=result, invariants=[continuity], steps=[])
        self.staging = dict(continuity=continuity, beats=[])
        self.routes = {}
        self.shots = []

    def add(self, name, box, z, design, parts, *, support=None, **rig):
        if name in self.objects:
            raise ValueError(f"Duplicate object {name}")
        self.objects[name] = dict(job=design, design=design, support=support or rig.get("parent", self.world))
        self.art["nodes"][name] = dict(parts=parts, **rig)
        self.art["sizes"][name] = box[2:]
        self.placements[name] = dict(box=box, z=z)

    def beat(self, at, focus, action, *, cue=None, state=None):
        beats = self.staging["beats"]
        beats.append(dict(at=at, focus=focus, action=action, cue=cue or focus, state=state or action))
        return len(beats) - 1

    def action(
        self,
        name,
        subject,
        phase,
        start,
        end,
        description,
        move,
        *,
        reference,
        after=(),
        relation=None,
        expect=None,
        view=None,
        **event,
    ):
        if name in self.routes:
            raise ValueError(f"Duplicate event {name}")
        self.events["steps"].append(
            dict(
                id=name,
                subject=subject,
                phase=phase,
                start=start,
                end=end,
                after=list(after),
                action=description,
                **event,
            )
        )
        self.routes[name] = dict(
            reference=reference, read=description, move=move, relation=relation, expect=expect, view=view
        )

    def design(self):
        palette = {self.style["background"]}
        for material in self.style["materials"].values():
            palette.update(
                material[k] for k in ("fill", "shade", "stroke", "shadow_color") if material.get(k)
            )
            palette.update(s["color"] for s in (material.get("gradient") or {}).get("stops", []))
        policy = "manual" if self.shots else "auto"
        treatment = dict(narrative=self.events["result"], camera=policy, style=self.style)
        subjects = list(
            dict.fromkeys(
                step["subject"] for step in self.events["steps"] if step["phase"] in {"process", "reaction"}
            )
        )
        return deepcopy(
            dict(
                id=self.id,
                direction=dict(
                    shape_language=self.shapes,
                    materials=self.materials,
                    lighting=self.lighting,
                    palette=sorted(palette),
                    treatments={self.id: treatment},
                ),
                sets=dict(world=self.world, subjects=subjects, objects=self.objects),
                art=self.art,
                layout=dict(
                    camera=policy, clearances=self.framing, placements=self.placements, shots=self.shots
                ),
                staging=self.staging,
                events=self.events,
                choreography=self.routes,
            )
        )
