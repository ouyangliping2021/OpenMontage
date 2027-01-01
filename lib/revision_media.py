"""Frame-exact, local-only replacement of selected pictures in a finished movie."""

from __future__ import annotations

import json
import re
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from pathlib import Path

from PIL import Image

FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-xerror"]
LOCAL = ["-protocol_whitelist", "file", "-noautorotate"]
PROBE = ["ffprobe", "-v", "error", "-protocol_whitelist", "file"]
# Work in the decoded native planes. RGB round trips would change even untouched pixels.
FORMATS = {"yuv420p": (2, 2), "yuv422p": (2, 1), "yuv444p": (1, 1)}
COLOR = ("color_range", "color_space", "color_transfer", "color_primaries", "chroma_location")


def _probe(path, *args):
    return subprocess.check_output([*PROBE, *args, str(path)], timeout=300)


@dataclass(frozen=True)
class Movie:
    width: int
    height: int
    fps: Fraction
    frames: int
    fmt: str
    sar: str
    color: dict
    audio: list

    @property
    def planes(self):
        match = re.fullmatch(r"yuva?(420|422|444)p(?:(10|12|16)le)?", self.fmt)
        if not match:
            raise ValueError(f"Unsupported pixel format for lossless revision: {self.fmt}")
        sub = FORMATS[f"yuv{match[1]}p"]
        return [(1, 1), sub, sub] + ([(1, 1)] if self.fmt.startswith("yuva") else [])

    @property
    def stride(self):
        return 2 if self.fmt.endswith("le") else 1

    @property
    def size(self):
        return sum((self.width // x) * (self.height // y) * self.stride for x, y in self.planes)

    def check_box(self, box):
        x, y, w, h = box
        if min(x, y) < 0 or min(w, h) <= 0 or x + w > self.width or y + h > self.height:
            raise ValueError("Box must be inside the frame")
        for sx, sy in self.planes:
            if x % sx or w % sx or y % sy or h % sy:
                raise ValueError(f"Align the box to the {sx}x{sy} chroma grid")

    def region(self, old, new, box):
        """Only copy selected samples, including the matching chroma and alpha planes."""
        x, y, w, h = box
        result = bytearray(old)
        offset = 0
        for sx, sy in self.planes:
            line = self.width // sx * self.stride
            width = w // sx * self.stride
            for row in range(y // sy, (y + h) // sy):
                start = offset + line * row + x // sx * self.stride
                result[start : start + width] = new[start : start + width]
            offset += line * (self.height // sy)
        return result


def inspect(path: Path) -> Movie:
    streams = json.loads(_probe(path, "-show_streams", "-of", "json"))["streams"]
    videos = [s for s in streams if s["codec_type"] == "video"]
    if len(videos) != 1 or any(s["codec_type"] not in ("video", "audio") for s in streams):
        raise ValueError("Revisions require one video track with optional audio tracks")
    v = videos[0]
    if any(side.get("rotation") for side in v.get("side_data_list", [])):
        raise ValueError("Rotated video cannot be revised without changing the canvas")
    pts = sorted(
        int(n)
        for n in _probe(
            path, "-select_streams", "v:0", "-show_entries", "packet=pts", "-of", "csv=p=0"
        ).splitlines()
        if n.strip()
    )
    step = Fraction(v["time_base"])
    rate = Fraction(v["avg_frame_rate"]) if v["avg_frame_rate"] != "0/0" else Fraction(0)
    if not pts or rate <= 0 or any(abs(float(t * step) - i / rate) > 0.00001 for i, t in enumerate(pts)):
        raise ValueError("Expected constant frame rate with one picture per tick starting at zero")
    audio = [
        {k: s.get(k) for k in ("codec_name", "sample_rate", "channels", "channel_layout", "time_base")}
        for s in streams
        if s["codec_type"] == "audio"
    ]
    movie = Movie(
        v["width"],
        v["height"],
        rate,
        len(pts),
        v["pix_fmt"],
        v.get("sample_aspect_ratio", "1:1"),
        {k: v[k] for k in COLOR if k in v},
        audio,
    )
    movie.check_box((0, 0, movie.width, movie.height))
    return movie


def _audio(path):
    # Compare packet payloads and timing, including audio offset and gapless AAC priming.
    raw = _probe(
        path,
        "-select_streams",
        "a",
        "-show_packets",
        "-show_data_hash",
        "sha256",
        "-show_entries",
        "packet=stream_index,pts_time,duration_time,data_hash",
        "-of",
        "compact=p=0",
    )
    return sha256(raw).hexdigest()


@contextmanager
def _pipe(command, *, writer=False):
    pipes = {"stdin" if writer else "stdout": subprocess.PIPE}
    with subprocess.Popen(command, **pipes) as process:
        try:
            with process.stdin if writer else process.stdout as stream:
                yield stream
            if process.wait(timeout=300):
                raise ValueError("FFmpeg failed to read or encode revision frames")
        finally:
            if process.poll() is None:
                process.kill()


def _decode(path, movie):
    return _pipe(
        [
            *FFMPEG,
            *LOCAL,
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-fps_mode",
            "passthrough",
            "-pix_fmt",
            movie.fmt,
            "-threads",
            "1",
            "-f",
            "rawvideo",
            "pipe:1",
        ]
    )


def _encoder(src, movie, dest):
    command = [
        *FFMPEG,
        "-copyts",
        "-f",
        "rawvideo",
        "-pixel_format",
        movie.fmt,
        "-video_size",
        f"{movie.width}x{movie.height}",
        "-framerate",
        str(movie.fps),
        "-i",
        "pipe:0",
        *LOCAL,
        "-i",
        str(src),
        "-map",
        "0:v:0",
        "-map",
        "1:a?",
        "-c:a",
        "copy",
        "-fps_mode:v",
        "passthrough",
        "-pix_fmt",
        movie.fmt,
        "-threads:v",
        "3",
    ]
    if dest.suffix == ".mov":
        command += ["-c:v", "ffv1", "-level", "3"]
    else:
        command += ["-c:v", "libx264", "-qp", "0", "-preset", "veryfast"]
    if movie.sar not in ("N/A", "0:1"):
        command += ["-vf", "setsar=" + movie.sar.replace(":", "/")]
    for key, value in movie.color.items():
        option = {
            "color_space": "colorspace",
            "color_transfer": "color_trc",
            "chroma_location": "chroma_sample_location",
        }.get(key, key)
        command += ["-" + option, value]
    return _pipe([*command, "-movflags", "+faststart", str(dest)], writer=True)


def _frame(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("Missing or truncated frame in revision source")
    return data


def _decoded_hashes(path):
    data = subprocess.check_output(
        [
            *FFMPEG,
            *LOCAL,
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-fps_mode",
            "passthrough",
            "-threads",
            "1",
            "-f",
            "framehash",
            "-hash",
            "sha256",
            "-",
        ],
        timeout=1800,
    )
    return [
        line.rsplit(b",", 1)[1].strip().decode()
        for line in data.splitlines()
        if line and not line.startswith(b"#")
    ]


def splice(src, movie, selected, replacements, dest, box=None):
    """Repackage once. No scene renderer runs here. Verify every decoded output frame."""
    expected, changed = [], []
    size = movie.size
    with (
        _decode(src, movie) as original,
        _decode(replacements, movie) as updates,
        _encoder(src, movie, dest) as out,
    ):
        for index in range(movie.frames):
            frame = _frame(original, size)
            if index in selected:
                update = _frame(updates, size)
                if box:
                    update = movie.region(frame, update, box)
                if update != frame:
                    changed.append(index)
                frame = update
            expected.append(sha256(frame).hexdigest())
            out.write(frame)
        if original.read(1) or updates.read(1):
            raise ValueError("Unexpected extra frames")
    if not changed:
        raise ValueError("No pixels changed in the selected region")
    if inspect(dest) != movie:
        raise ValueError("Revision changed timing, canvas, color or stream properties")
    if _decoded_hashes(dest) != expected:
        raise ValueError("Decoded frame verification failed, revision blocked")
    if movie.audio and _audio(src) != _audio(dest):
        raise ValueError("Audio packet or timing mismatch, revision blocked")
    return changed


def check_replacement(path, movie, count):
    if path.suffix.lower() == ".png":
        with Image.open(path) as image:
            if (
                image.format != "PNG"
                or image.size != (movie.width, movie.height)
                or count != 1
                or image.n_frames != 1
            ):
                raise ValueError("Supply one full-resolution PNG for one frame")
    elif path.suffix.lower() in (".mp4", ".mov"):
        other = inspect(path)
        if (other.frames, other.width, other.height, other.fps) != (
            count,
            movie.width,
            movie.height,
            movie.fps,
        ):
            raise ValueError("Replacement must match selected frame count, resolution and fps")
    else:
        raise ValueError("Use a single PNG or a matching MP4/MOV clip")


def extract(src, directory, selected, start):
    """Write one full-size PNG per requested picture. Returned numbers are 1-based."""
    from itertools import groupby

    expr = []
    for _, group in groupby(enumerate(selected), key=lambda pair: pair[1] - pair[0]):
        run = [index for _, index in group]
        expr.append(f"between(n,{run[0]},{run[-1]})")
    script = directory / "selection.txt"
    script.write_text("select='" + "+".join(expr) + "'", encoding="ascii")
    subprocess.run(
        [
            *FFMPEG,
            *LOCAL,
            "-i",
            str(src),
            "-map",
            "0:v:0",
            "-filter_script:v",
            str(script),
            "-fps_mode",
            "passthrough",
            "-frames:v",
            str(len(selected)),
            "-threads",
            "1",
            "-start_number",
            "0",
            str(directory / "%08d.png"),
        ],
        check=True,
        timeout=300,
    )
    script.unlink()
    for i, n in enumerate(selected):
        (directory / f"{i:08d}.png").rename(directory / f"frame-{n - start + 1:08d}.png")
