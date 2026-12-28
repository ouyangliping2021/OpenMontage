"""Local, bounded measurements. A contrast centroid is a proxy, never a semantic label."""

import math
import statistics
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

from lib.export_probe import probe_output
from lib.visual_workflow import _write

STILLS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEOS = {".mp4", ".mov", ".mkv", ".webm", ".m4v"}


def palette_analyzer(image):
    pal = image.convert("RGB").resize((96, 54)).quantize(colors=6)
    rgb = pal.getpalette()
    return [
        dict(color="#" + bytes(rgb[i * 3 : i * 3 + 3]).hex().upper(), share=round(n / (96 * 54), 4))
        for n, i in sorted(pal.getcolors(), reverse=True)
    ]


def composition_analyzer(gray):
    import cv2

    h, w = gray.shape
    # Local texture and silhouette boundaries, normalized to the decoded frame.
    weight = cv2.absdiff(gray, cv2.GaussianBlur(gray, (0, 0), 5))
    m = cv2.moments(weight)
    center = [round(m["m10"] / m["m00"] / w, 4), round(m["m01"] / m["m00"] / h, 4)] if m["m00"] else None
    return dict(
        contrast_centroid=center,
        luma=round(float(gray.mean()), 2),
        contrast=round(float(gray.std()), 2),
        sharpness=round(float(cv2.Laplacian(gray, cv2.CV_32F).var()), 2),
    )


def motion_analyzer(prev, gray):
    """Sparse Lucas-Kanade flow. Report measured *image* motion, not inferred camera intent."""
    import cv2

    pts = cv2.goodFeaturesToTrack(prev, 180, 0.01, 6)
    unknown = dict(motion="uncertain", inliers=0)
    if pts is None or len(pts) < 5:
        return unknown
    dest, ok, _ = cv2.calcOpticalFlowPyrLK(prev, gray, pts, None)
    if dest is None or ok.sum() < 5:
        return unknown
    mask = ok.ravel() == 1
    mat, inliers = cv2.estimateAffinePartial2D(pts[mask], dest[mask], ransacReprojThreshold=2)
    if mat is None or inliers.sum() < 5:
        return unknown
    h, w = gray.shape
    dx, dy = mat @ [w / 2, h / 2, 1] - [w / 2, h / 2]
    scale = math.hypot(*mat[0, :2])
    roll = math.degrees(math.atan2(mat[1, 0], mat[0, 0]))
    kind = "static"
    if inliers.mean() < 0.5:
        kind = "uncertain"
    elif abs(scale - 1) > 0.024:
        kind = "expand" if scale > 1 else "contract"
    elif abs(roll) > 1.4:
        kind = "rotate"
    elif math.hypot(dx, dy) > 1.5:
        kind = "horizontal" if abs(dx) > abs(dy) else "vertical"
    return dict(
        motion=kind,
        inliers=int(inliers.sum()),
        confidence=round(float(inliers.mean()), 3),
        dx=round(float(dx / w), 5),
        dy=round(float(dy / h), 5),
        scale=round(scale, 4),
        roll=round(roll, 2),
    )


def _samples(path):
    if not path.is_file() or path.suffix.lower() not in STILLS | VIDEOS:
        raise ValueError("Expected a local reference image or movie")
    if path.suffix.lower() in STILLS:
        with Image.open(path) as im:
            im.thumbnail((384, 384))
            yield 0, 0, ImageOps.exif_transpose(im).convert("RGB")
        return
    media = probe_output(path)
    duration = media["duration_seconds"]
    if duration > 3600:
        raise ValueError("Trim the reference to at most one hour")
    w, h = map(int, media["resolution"].split("x"))
    w, h = [max(2, round(320 * x / max(w, h))) for x in (w, h)]
    rate = min(6, 480 / duration)
    # Never allow network protocols or playlist demuxers when inspecting local assets.
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-format_whitelist",
        "mov,matroska,webm",
        "-noautorotate",
        "-i",
        str(path.resolve()),
        "-an",
        "-vf",
        f"fps={rate}:round=up,scale={w}:{h}",
        "-frames:v",
        "480",
        "-pix_fmt",
        "rgb24",
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "-",
    ]
    buf = subprocess.check_output(cmd, timeout=180)
    size = w * h * 3
    if not buf or len(buf) % size:
        raise ValueError("No complete reference frames")
    for i in range(len(buf) // size):
        yield i / rate, duration, Image.frombytes("RGB", (w, h), buf[i * size : (i + 1) * size])


def grid(items, columns=3, size=(320, 180)):
    if not items:
        raise ValueError("No panels")
    w, h = size
    columns = min(columns, len(items))
    canvas = Image.new("RGB", (columns * w, math.ceil(len(items) / columns) * (h + 26)), "#101926")
    draw = ImageDraw.Draw(canvas)
    for i, (picture, title) in enumerate(items):
        x, y = i % columns * w, i // columns * (h + 26)
        panel = ImageOps.pad(picture.convert("RGB"), (w - 4, h), color="#172333")
        canvas.paste(panel, (x + 2, y))
        draw.text((x + 6, y + h + 5), title[: w // 6], fill="#DFEFEE")
    return canvas


def _charts(folder, shots, flow, duration):
    def svg(name, content):
        _write(
            folder / name,
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 180"><rect width="960" height="180" fill="#101926"/>{content}</svg>',
            script=True,
        )

    cells = []
    for i, s in enumerate(shots):
        x = 960 * s["start"] / (duration or 1)
        w = 960 * (s["end"] - s["start"]) / (duration or 1)
        cells.append(f'<rect x="{x}" y="28" width="{max(1, w - 2)}" height="104" fill="{s["color"]}"/>')
        if w > 58:
            cells.append(f'<text fill="white" x="{x + 4}" y="157">{i + 1} · {s["start"]:.1f}s</text>')
    svg("reference_timeline.svg", "".join(cells))
    paths = []
    for field, color in [("dx", "#FFBE6E"), ("dy", "#5FDFC3")]:
        points = " ".join(f"{960 * m['at'] / (duration or 1)},{90 - 300 * m.get(field, 0)}" for m in flow)
        paths.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2"/>')
    svg(
        "motion_paths.svg",
        '<path d="M0 90H960" stroke="#607080"/><text x="12" y="20" fill="white">Image shift per sample · horizontal (gold) / vertical (green)</text>'
        + "".join(paths),
    )


def shot_analyzer(path: Path, folder=None):
    """One decode supplies cuts, composition, flow, palette and timestamped review cues."""
    import cv2

    prev = prior_hist = None
    frames, shots, flow, swatches, warnings, tiles = [], [], [], [], [], []
    for t, duration, img in _samples(path):
        at = round(t, 5)
        gray = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2GRAY)
        small = np.array(img.resize((48, 32)))
        hist = np.histogramdd(small.reshape(-1, 3), bins=8, range=[(0, 256)] * 3)[0].astype("float32")
        score = 0 if prev is None else cv2.compareHist(prior_hist, hist, cv2.HISTCMP_BHATTACHARYYA)
        delta = 0 if prev is None else float(cv2.absdiff(gray, prev).mean())
        cut = prev is None or (score > 0.62 and delta > 12) or delta > 82
        motion = dict(motion="cut" if prev is not None else "start") if cut else motion_analyzer(prev, gray)
        flow.append(dict(at=at, delta=round(delta, 2), **motion))
        comp = composition_analyzer(gray)
        frames.append(dict(at=at, cut_score=round(score, 3), **comp))
        colors = palette_analyzer(img)
        swatches.append(dict(at=at, colors=colors))
        if cut:
            if shots:
                shots[-1]["end"] = at
            shots.append(dict(start=at, end=duration, color=colors[0]["color"]))
        if (
            folder
            and (cut or len(frames) % max(1, math.ceil(min(480, 6 * duration) / 12)) == 0)
            and len(tiles) < 24
        ):
            tiles.append((img, f"{at:.2f}s   {motion['motion']}"))
        for issue, flag in [
            ("low contrast", comp["contrast"] < 8),
            ("soft edges", comp["sharpness"] < 6),
            ("abrupt change", cut and prev is not None),
            ("still interval", prev is not None and delta < 0.1),
        ]:
            if flag:
                warnings.append(dict(at=at, issue=issue))
        prev, prior_hist = gray, hist
    lengths = [round(s["end"] - s["start"], 5) for s in shots]
    pacing = dict(
        duration=duration, median_shot=statistics.median(lengths), lengths=lengths, samples=len(frames)
    )
    result = dict(
        shot_analysis=shots,
        pacing=pacing,
        composition_analysis=frames,
        motion_analysis=flow,
        color_analysis=swatches,
        warnings=warnings,
    )
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        for k, v in result.items():
            _write(folder / f"{k}.json", v)
        grid(tiles).save(folder / "contact_sheet.png")
        _charts(folder, shots, flow, duration)
    return result


def revision_compare(before, after, dest=None):
    with Image.open(before) as a, Image.open(after) as b:
        a = a.convert("RGB")
        b = ImageOps.pad(b.convert("RGB"), a.size)
        diff = ImageChops.difference(a, b)
        if dest:
            grid([(a, "Before"), (b, "After"), (diff, "Absolute RGB difference")], size=(480, 320)).save(
                dest
            )
        return dict(
            mean_absolute_error=round(float(np.asarray(diff).mean()), 3),
            changed_fraction=round(float((np.asarray(diff).max(axis=2) > 12).mean()), 5),
        )


def _card_text(draw, y, text):
    # Respect glyph widths, including unspaced CJK studies. Full text lives in observations.json.
    for name in ("NotoSansCJK-Regular.ttc", "DejaVuSans.ttf"):
        try:
            font = ImageFont.truetype(name, 16)
            break
        except OSError:
            font = ImageFont.load_default()
    remaining = " ".join(text.split())
    for row in range(3):
        if not remaining:
            break
        limit = min(128, len(remaining))
        while limit > 1 and font.getlength(remaining[:limit]) > 580:
            limit -= 1
        if limit < len(remaining):
            gap = remaining.rfind(" ", 0, limit)
            if gap > limit // 2:
                limit = gap
        line = remaining[:limit]
        remaining = remaining[limit:].lstrip()
        if remaining and row == 2:
            line += "…"
        draw.text((18, y + row * 23), line, fill="white", font=font)


def visual_reference_board(folder, research, inputs):
    items = []
    for src in research.sources:
        p = folder / "reference" / src.id
        result = shot_analyzer(inputs[src.id], p)
        duration = result["pacing"]["duration"]
        for note in research.observations:
            if note.source == src.id and (note.at >= duration if duration else note.at != 0):
                raise ValueError(f"{src.id}: observation outside source duration")
        with Image.open(p / "contact_sheet.png") as sheet:
            items.append((sheet.copy(), src.id))
    if not items:
        for i, o in enumerate(research.observations):
            card = Image.new("RGB", (640, 360), "#142839")
            draw = ImageDraw.Draw(card)
            for j, word in enumerate(("Observe", "Retain", "Change")):
                draw.text((18, 15 + 114 * j), word.upper(), fill="#7ADCCC")
                _card_text(draw, 35 + 114 * j, [o.evidence, o.retain, o.change][j])
            items.append((card, f"Study {i + 1} · authored"))
    out = folder / "research"
    out.mkdir(exist_ok=True)
    grid(items, 2, (640, 360)).save(out / "reference_board.png")
    _write(out / "sources.json", research.model_dump()["sources"])
    _write(out / "observations.json", research.model_dump()["observations"])
