"""Bounded local observations. Heuristics suggest roles, never grant rights."""
from __future__ import annotations

from io import BytesIO
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageOps, ImageStat

ROLES = ("evidence", "footage", "reference", "brand", "audio", "pending", "excluded", "invalid")
INCLUDE = {"footage", "brand", "audio"}
TAGS = {
    "restricted": r"机密|内部(参考|资料|使用)|禁止(使用|上屏|外传)|confidential|internal.only|do.not.use",
    "reference": r"参考|竞品|灵感|样片|reference|inspiration|competitor|moodboard",
    "brand": r"品牌|商标|徽标|标志|logo|brand|wordmark|字体|font",
    "product": r"产品|主图|实拍|product|packshot|demo|演示",
    "company": r"公司|办公|厂房|环境|office|factory|company",
    "manual": r"手册|说明书|操作指南|manual|instructions|guide",
    "interview": r"采访|访谈|interview|podcast",
    "music": r"背景音|音乐|配乐|music|bgm|soundtrack",
    "speech": r"录音|旁白|配音|speech|narrat|voice",
    "source": r"原片|原始|素材|拍摄|footage|raw.clip|b.?roll|capture",
}


def classify(names, kind, data, unresolved="review"):
    text = " ".join(names) + " " + " ".join(p["text"][:250] for p in data.get("parts", [])[:20])
    text += " " + data.get("description", "")
    tags = [tag for tag, pattern in TAGS.items() if re.search(pattern, text, re.I)]
    if "restricted" in tags:
        role = "pending"
    elif "reference" in tags:
        role = "reference"
    elif kind == "document":
        role = "evidence"
    elif "brand" in tags:
        role = "brand"
    elif kind == "audio":
        role = "audio"
    elif set(tags) & {"product", "company", "interview", "source"}:
        role = "footage"
    else:
        role = "pending"
    if role == "pending":
        role = {"reference": "reference", "exclude": "excluded"}.get(unresolved, "pending")
    return role, tags


def _ffmpeg(path, *args, offset=0):
    return subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
        "-ss", str(offset), "-i", str(path), "-threads", "1", *args, "pipe:1",
    ], capture_output=True, check=True, timeout=30).stdout


def _image_info(image):
    stats = ImageStat.Stat(image.convert("RGB"))
    gray = ImageStat.Stat(image.convert("L"))
    return {"color": "#%02x%02x%02x" % tuple(round(channel) for channel in stats.mean),
            "luminance": round(gray.mean[0]), "contrast": round(gray.stddev[0])}


def _scene_changes(path, duration):
    # Low-resolution samples at half-second intervals keep memory bounded.
    # Candidates are navigation aids, never frame-accurate edit decisions.
    seconds = min(duration or 180, 180)
    raw = _ffmpeg(path, "-t", str(seconds), "-an", "-vf", "fps=2,scale=64:36",
                  "-pix_fmt", "rgb24", "-f", "rawvideo")
    pixels = np.frombuffer(raw, dtype="uint8").reshape(-1, 36, 64, 3).astype("int16")
    deltas = np.abs(np.diff(pixels, axis=0)).mean(axis=(1, 2, 3))
    candidates = [float(i+1)/2 for i in np.flatnonzero(deltas > 38)]
    return {"scene_scan_seconds": seconds, "possible_scene_changes": candidates[:32]}


def _video(path, duration, features):
    times = [duration * fraction for fraction in (.05, .275, .5, .725, .95)] if duration else [0]
    sheet = Image.new("RGB", (160 * len(times), 96), "#182027")
    samples, previous = [], None
    for i, t in enumerate(times):
        raw = _ffmpeg(path, "-frames:v", "1", "-vf", "scale=160:96:force_original_aspect_ratio=decrease",
                      "-f", "image2pipe", "-vcodec", "mjpeg", offset=t)
        if not raw:
            continue
        frame = Image.open(BytesIO(raw)).convert("RGB")
        sheet.paste(frame, (160*i+(160-frame.width)//2, (96-frame.height)//2))
        pixels = np.asarray(frame.resize((32, 18)), dtype=float)
        change = float(np.abs(previous-pixels).mean()) if previous is not None else 0
        samples.append({"seconds": round(t, 3), "change": round(change, 1), **_image_info(frame)})
        previous = pixels
    if not samples:
        raise ValueError("No decoded frames")
    features["samples"] = samples
    try:
        features.update(_scene_changes(path, duration))
    except (OSError, subprocess.SubprocessError, ValueError):
        features["possible_scene_changes"] = [s["seconds"] for s in samples if s["change"] >= 38]
        features["scene_scan_unavailable"] = True
    return sheet


def _waveform(path, features):
    raw = _ffmpeg(path, "-t", "60", "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le")
    signal = np.frombuffer(raw, dtype="<i2").astype(float) / 32768
    if not len(signal):
        raise ValueError("No samples")
    features.update(sample_seconds=round(len(signal)/8000, 2),
                    peak=round(float(np.abs(signal).max()), 4),
                    rms=round(float(np.sqrt(np.mean(signal**2))), 4))
    image = Image.new("RGB", (480, 100), "#172633")
    draw = ImageDraw.Draw(image)
    for i, part in enumerate(np.array_split(signal, min(len(signal), 240))):
        height = int(np.abs(part).max() * 48)
        draw.line((2*i, 50-height, 2*i, 50+height), fill="#84daca")
    return image


def analyze_media(path, kind, data, preview):
    """Persist only a generated JPEG for board display. Originals stay in place."""
    probe = data["technical_probe"]
    details = {}
    risks = data.setdefault("quality_risks", [])
    if kind == "image":
        with Image.open(path) as src:
            if src.width*src.height > 64_000_000:
                raise ValueError("Large image")
            frame = ImageOps.exif_transpose(src)
            frame.thumbnail((480, 320))
            image = frame.convert("RGB")
        details = _image_info(image)
        if details["contrast"] < 6:
            risks.append("Very low contrast")
    else:
        streams = {s["codec_type"] for s in probe["streams"] if "codec_type" in s}
        if kind not in streams:
            raise ValueError("Unexpected stream")
        duration = float(probe.get("format", {}).get("duration", 0))
        if not math.isfinite(duration) or duration < 0:
            raise ValueError("Invalid duration")
        details.update(duration=duration, has_audio="audio" in streams)
        if kind == "video":
            image = _video(path, duration, details)
        else:
            image = _waveform(path, details)
            if details["peak"] < .001:
                risks.append("Near-silent sample")
    preview.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=preview.parent, delete=False) as tmp:
        image.save(tmp, format="JPEG", quality=83)
    os.replace(tmp.name, preview)
    data["features"] = details


def transcribe_local(path: Path, model: Path):
    """Opt-in transcription from an already installed model, with no download."""
    if not model.is_dir() or not (model / "model.bin").is_file() or not (model / "tokenizer.json").is_file():
        raise ValueError("Provide an installed faster-whisper model directory including tokenizer.json")
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise ValueError("Install optional faster-whisper for speech recognition") from exc
    engine = WhisperModel(str(model.resolve()), device="cpu", compute_type="int8", local_files_only=True)
    segments, _ = engine.transcribe(str(path), vad_filter=True)
    return [{"locator": f"{part.start:.2f}-{part.end:.2f}s", "text": part.text.strip()}
            for part in segments if part.text.strip()]
