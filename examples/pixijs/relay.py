"""An editable example of contact and follow-through in a single local scene."""

from lib.scene_builder import SceneBuilder


def relay():
    scene = SceneBuilder(
        "relay",
        world="A horizontal guide rail",
        size=[480, 270],
        initial="A ball waits to the left of a still wheel",
        trigger="The ball rolls right into the wheel",
        result="The wheel spins down after contact",
        continuity="The wheel stays on its axle",
        framing="Both silhouettes remain in the central band",
        shapes="Circular cut-outs",
        materials="Painted steel",
        lighting="Soft overhead fill",
        style=dict(
            background="#112338",
            materials={
                "brass": {"fill": "#FFC362"},
                "blue": {"fill": "#46B8CB"},
                "mark": {"fill": "#FBFBED"},
                "rail": {"fill": "#38506A"},
            },
        ),
    )
    scene.add(
        "rail",
        [20, 176, 440, 8],
        0,
        "Base rail",
        [
            dict(kind="rect", position=[220, 4], size=[440, 8], material="rail"),
        ],
    )
    for name, x, color in [("ball", 60, "brass"), ("wheel", 320, "blue")]:
        scene.add(
            name,
            [x, 96, 80, 80],
            1,
            "Marked rotating disc",
            [
                dict(kind="ellipse", position=[40, 40], size=[80, 80], material=color),
                dict(kind="ellipse", position=[40, 16], size=[14, 14], material="mark"),
            ],
            support="rail",
        )
    start = scene.beat(0, "ball", "Ball begins to roll")
    hit = scene.beat(1, "ball", "Ball reaches the wheel")
    stop = scene.beat(2.5, "wheel", "Wheel comes to rest")
    scene.action(
        "roll",
        "ball",
        "process",
        start,
        hit,
        "Roll across the rail",
        dict(delta=[180, 0], turn=258, ease="in"),
        reference="wheel",
    )
    scene.action(
        "spin",
        "wheel",
        "reaction",
        hit,
        stop,
        "Spin the wheel on its fixed axle",
        dict(turn=-235, ease="out"),
        after=["roll"],
        reference="ball",
    )
    return scene.design()


if __name__ == "__main__":
    import json

    print(json.dumps(relay()))
