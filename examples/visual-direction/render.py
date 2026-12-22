"""Render the bundled silent lever study with optional Playwright and FFmpeg."""
import argparse
import base64
from pathlib import Path
import shutil
import subprocess

from playwright.sync_api import sync_playwright


def render(output: Path):
    if output.exists():
        raise FileExistsError(f"Use a new path for the study: {output}")
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=shutil.which("chromium"), args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.route("**/*", lambda route: route.abort())
        page.evaluate("window.captureMode = true")
        page.set_content(Path(__file__).with_name("lever.html").read_text(encoding="utf-8"))
        args = [
            "ffmpeg", "-v", "error", "-n", "-f", "image2pipe", "-framerate", "30", "-c:v", "mjpeg",
            "-i", "-", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-crf", "15", "-preset", "fast",
            "-movflags", "+faststart", str(output.resolve()),
        ]
        with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
            for frame in range(210):
                jpeg = page.evaluate("""t => {
                    drawAt(t)
                    return document.querySelector('canvas').toDataURL('image/jpeg', .975).split(',')[1]
                }""", frame / 30)
                encoder.stdin.write(base64.b64decode(jpeg))
        if encoder.returncode:
            raise subprocess.CalledProcessError(encoder.returncode, args)
        browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    render(parser.parse_args().output)
