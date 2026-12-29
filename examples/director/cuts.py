"""Alternative design for the director example. Run with python -m examples.director.cuts."""

import json

from examples.pixijs.relay import relay


def study():
    scene = relay()
    scene["direction"]["treatments"]["relay"]["camera"] = "manual"
    scene["staging"]["beats"][1]["focus"] = "wheel"
    scene["layout"].update(
        camera="manual",
        shots=[
            dict(
                start=0,
                framing="approach",
                target="ball",
                offset=[8, 0],
                end_zoom=2.62,
                zoom_ease="out",
                purpose="Enlarge the disc to match the wheel at impact",
            ),
            dict(
                start=1,
                framing="insert",
                target="wheel",
                end_zoom=1.85,
                hold=0.45,
                zoom_ease="out",
                purpose="Follow the mark, then hold as the wheel settles",
            ),
        ],
    )
    scene["camera_plan"] = dict(
        coverage=[dict(start=0, size="wide"), dict(start=1, size="close")],
        cuts=[
            dict(
                start=1,
                kind="graphic",
                outgoing="ball",
                incoming="wheel",
                reason="Repeat the circular outline on the other side of the collision",
            )
        ],
    )
    return scene


if __name__ == "__main__":
    print(json.dumps(study()))
