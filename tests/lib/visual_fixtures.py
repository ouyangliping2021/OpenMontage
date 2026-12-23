"""A tiny programmed film with actual still, draft and final rendering."""
import json
import shutil
import subprocess

from PIL import Image, ImageDraw

from lib.checkpoint import init_project
from lib.production_plan import Plan, digest
from lib.visual_workflow import advance, pose_at


def frozen(tmp_path, data):
    """Simulate an on-disk plan frozen before visual production became mandatory."""
    project = init_project("film", title="Film", pipeline_dir=tmp_path,
                           production_plan=dict(data, version="1.5"))
    path = project / "production_plan.json"
    plan = Plan.model_validate(dict(data, version=data.get("version", "1.3"))).model_dump()
    path.write_text(json.dumps(plan))
    marker = project / "project.json"
    marker.write_text(json.dumps(dict(json.loads(marker.read_text()), plan_id=digest(plan))))
    return project


def phases(count=1):
    scenes = []
    data = {"scenes": {"version": "1.0", "scenes": scenes},
            "direction": dict(shape_language="Discs", materials="Paper", lighting="Side",
                              palette=["navy", "orange"]),
            "sets": {}, "layout": {}, "staging": {}, "motion": {}}
    for n in range(count):
        k = f"s{n}"
        scenes.append(dict(id=k, type="animation", start_seconds=n, end_seconds=n+1,
                           description="Disc rolls across rail", shot_intent="Compare positions"))
        data["sets"][k] = dict(world="Table", subjects=["disc"], objects={
            "disc": dict(job="Signal", design="Orange circle", support="Rail")})
        data["layout"][k] = dict(clearances="Leave rail empty", camera="Locked",
                                  placements={"disc": dict(box=[10, 30, 26, 26], z=1)})
        data["staging"][k] = dict(continuity="Same rail", beats=[
            dict(at=n+t, focus="disc", action="Move", cue="Leading edge", state=f"pose {i}")
            for i, t in enumerate((.1, .4, .6))])
        data["motion"][k] = dict(actions=[dict(subject="disc", cause="Push", effect="Cross rail",
            start=0, end=2, landmarks=[dict(uv=[.3,.5], color="#ed8730"), dict(uv=[.7,.5], color="#ed8730")])],
            tracks={"disc": dict(pivot=[.5, .5], constraint="Roll on rail",
            poses=[dict(box=[x, 30, 26, 26], angle=x, ease="smooth") for x in (10, 60, 110)])})
    return data


def draw(scene, t):
    image = Image.new("RGB", (160, 90), "#0f1834")
    x, y, w, h = pose_at(scene, t)["disc"]["box"]
    ImageDraw.Draw(image).ellipse((x, y, x+w, y+h), fill="#ed8730")
    return image


def render(project, output, count=1, *, draft=False, cuts=False):
    frames = []
    for n in range(count):
        scene = json.loads((project / "artifacts/visual/timeline.json").read_text())[f"s{n}"]
        times = [.1]*4 + [.4]*2 + [.6]*4 if cuts else [t/10 for t in range(10)]
        frames.extend(draw(scene, n+t).tobytes() for t in times)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                    "-s", "160x90", "-r", "10", "-i", "-", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                    "-crf", "28" if draft else "15", str(output)], input=b"".join(frames), check=True)


def prepare(project, count=1):
    for step, data in phases(count).items():
        advance(project, step, data)
    paths = {}
    for n in range(count):
        k = f"s{n}"
        scene = json.loads((project / f"artifacts/scenes/{k}.json").read_text())
        paths[k] = []
        for i, beat in enumerate(scene["board"]["beats"]):
            rel = f"artifacts/{k}-{i}.png"
            draw(scene, beat["at"]).save(project / rel)
            paths[k].append(rel)
    advance(project, "keyframes", paths)
    advance(project, "inspect", {k: "Check silhouette and movement" for k in paths})
    shutil.copyfile(__file__, project / "animation.py")
    advance(project, "sources", dict(entry="animation.py", sources=["animation.py"]))
    return paths


def produce(project, video, count=1):
    paths = prepare(project, count)
    render(project, project / "renders/test.mp4", count, draft=True)
    advance(project, "preview", dict(video="renders/test.mp4", sources=["animation.py"]))
    advance(project, "ready", {k: "Confirmed arc at playback speed" for k in paths})
    render(project, video, count)
