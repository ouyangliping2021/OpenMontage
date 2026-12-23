"""Render the bundled silent lever study with optional Playwright and FFmpeg."""
import argparse
import base64
import json
from pathlib import Path
import shutil
import subprocess

from playwright.sync_api import sync_playwright


def render(output: Path, scene=None, stills=False, preview=False, sample=None):
    if scene:
        from lib.visual_workflow import pose_at
        scene = json.loads(scene.read_text(encoding="utf-8"))
        sample = lambda t: pose_at(scene, t)
    if stills and not scene:
        raise ValueError("--stills needs a compiled --scene")
    fps = 15 if preview else 30
    if output.exists():
        raise FileExistsError(f"Use a new path for the study: {output}")
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=shutil.which("chromium"), args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.route("**/*", lambda route: route.abort())
        page.evaluate("window.captureMode = true")
        page.set_content(Path(__file__).with_name("lever.html").read_text(encoding="utf-8"))
        def image(t, mime):
            poses = sample(t) if sample else None
            result = page.evaluate("""([t, poses, mime]) => {
                drawAt(t, poses)
                return document.querySelector('canvas').toDataURL(mime, .975).split(',')[1]
            }""", [t, poses, mime])
            return base64.b64decode(result)

        if stills:
            output.mkdir(parents=True)
            for i, beat in enumerate(scene["board"]["beats"]):
                (output / f"{i}.png").write_bytes(image(beat["at"], "image/png"))
            browser.close()
            return
        args = [
            "ffmpeg", "-v", "error", "-n", "-f", "image2pipe", "-framerate", str(fps), "-c:v", "mjpeg",
            "-i", "-", *(["-vf", "scale=960:540"] if preview else []), "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "15", "-preset", "fast",
            "-movflags", "+faststart", str(output.resolve()),
        ]
        with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
            for frame in range(7 * fps):
                encoder.stdin.write(image(frame / fps, "image/jpeg"))
        if encoder.returncode:
            raise subprocess.CalledProcessError(encoder.returncode, args)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scene", type=Path)
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--stills", action="store_true")
    kind.add_argument("--preview", action="store_true")
    render(**vars(parser.parse_args()))
