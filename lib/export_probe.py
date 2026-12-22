"""Technical checks on the actual file before delivery."""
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


def export_path(project: Path, path: str) -> Path:
    root = project.resolve()
    source = Path(path).resolve()
    if not source.is_relative_to(root):
        source = (root / path).resolve()
    if not source.is_relative_to(root) or not source.is_file() or not source.stat().st_size:
        raise CheckpointValidationError("missing or invalid project export")
    return source


def export_records(project, artifacts, *, probe_plan=None):
    """Bind the exact media bytes. Only probe the files when accepting new work."""
    from lib.file_digest import fingerprint

    outputs = artifacts.get("render_report", {}).get("outputs", [])
    if not outputs or len({o["path"] for o in outputs}) != len(outputs):
        raise CheckpointValidationError("missing or duplicate exports")
    records = {}
    for i, output in enumerate(outputs, 1):
        src = export_path(project, output["path"])
        if not output["duration_seconds"] > 0:
            raise CheckpointValidationError("missing or invalid project export")
        if probe_plan is not None:
            verify_output(probe_plan, src, output)
        alias = f"clip-{i:02d}{src.suffix.lower()}"
        records[alias] = {"path": output["path"], "duration": output["duration_seconds"],
                          "sha256": fingerprint(src)}
    return records
