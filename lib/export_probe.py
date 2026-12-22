"""Technical checks on the actual file before a dynamic project's final review."""
import json
import math
from pathlib import Path
import subprocess

from lib.checkpoint import CheckpointValidationError
from lib.production_plan import Plan


def probe_output(path: Path) -> dict:
    try:
        raw = subprocess.run([
            "ffprobe", "-v", "error", "-protocol_whitelist", "file",
            "-show_streams", "-show_format", "-of", "json", str(path.resolve()),
        ], capture_output=True, check=True, timeout=45)
        media = json.loads(raw.stdout)
        video = next(s for s in media["streams"] if s["codec_type"] == "video"
                     and not s.get("disposition", {}).get("attached_pic"))
        duration = float(video.get("duration", media["format"].get("duration")))
        if not math.isfinite(duration) or duration <= 0 or min(video["width"], video["height"]) <= 0:
            raise ValueError("No playable frames")
        audio = next((s for s in media["streams"] if s["codec_type"] == "audio"), None)
        return {"path": str(path), "format": path.suffix[1:], "codec": video["codec_name"],
                "resolution": f"{video['width']}x{video['height']}", "duration_seconds": duration,
                **({"audio_codec": audio["codec_name"]} if audio else {})}
    except (OSError, subprocess.SubprocessError, StopIteration, KeyError, TypeError, ValueError) as exc:
        raise CheckpointValidationError(f"Cannot verify export {path.name} with ffprobe") from exc


def verify_output(plan: Plan, path: Path, declared: dict) -> None:
    actual = probe_output(path)
    if (actual["resolution"] != declared["resolution"]
            or plan.resolution and actual["resolution"] != plan.resolution
            or abs(actual["duration_seconds"] - declared["duration_seconds"]) > 0.15
            or plan.duration_seconds and abs(actual["duration_seconds"] - plan.duration_seconds) > 0.15
            or plan.require_audio and not actual.get("audio_codec")):
        raise CheckpointValidationError(f"Export differs from report or plan: {actual}")
