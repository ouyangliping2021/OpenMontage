"""Local, content-addressed material index. Never follow links inside an input tree."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

from lib.checkpoint import CheckpointValidationError
from lib.production_plan import load_plan
from lib.source_media_review import detect_media_type, _probe_image

_DOCUMENTS = {".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx"}
_MAX_CHARS = 2_000_000


def _write(path: Path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, path)


def fingerprint(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _documents(path):
    suffix = path.suffix.lower()
    if path.stat().st_size > 64 * 1024**2:
        raise ValueError("Split large documents before indexing")
    if suffix in {".xlsx", ".docx"}:
        with ZipFile(path) as archive:
            if sum(f.file_size for f in archive.infolist()) > 128 * 1024**2:
                raise ValueError("Office document expands beyond the extraction limit")
    if suffix == ".pdf":
        from pypdf import PdfReader
        for i, page in enumerate(PdfReader(path).pages, 1):
            yield f"page {i}", page.extract_text() or ""
    elif suffix == ".docx":
        from docx import Document
        doc = Document(path)
        for i, paragraph in enumerate(doc.paragraphs, 1):
            yield f"paragraph {i}", paragraph.text
        for i, table in enumerate(doc.tables, 1):
            for n, row in enumerate(table.rows, 1):
                yield f"table {i} row {n}", " | ".join(c.text for c in row.cells)
    elif suffix == ".xlsx":
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            for sheet in book:
                if sheet.max_row and sheet.max_row > 100_000:
                    raise ValueError("Split large sheets before indexing")
                for i, row in enumerate(sheet.values, 1):
                    yield f"{sheet.title}!{i}", " | ".join(str(c) if c is not None else "" for c in row)
        finally:
            book.close()
    else:
        with path.open(encoding="utf-8-sig") as stream:
            for i, line in enumerate(stream, 1):
                yield f"line {i}", line


def _extract(path, kind):
    if kind == "document":
        parts, count = [], 0
        for locator, text in _documents(path):
            if not text.strip():
                continue
            count += len(text)
            if count > _MAX_CHARS or len(parts) >= 100_000:
                raise ValueError("Split material before indexing")
            parts.append({"locator": locator, "text": text.strip()})
        if not parts:
            raise ValueError("No extractable text. Supply a transcript or OCR")
        return {"parts": parts}
    if kind == "image":
        return _probe_image(path)
    raw = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                          "-show_entries", "stream=codec_type,codec_name,width,height,channels:format=duration",
                          "-of", "json", str(path)], capture_output=True, check=True, timeout=45)
    return {"technical_probe": json.loads(raw.stdout)}


def _paths(project):
    for root in load_plan(project).materials:
        base = Path(root).resolve(strict=True)
        if base == project or project.is_relative_to(base):
            raise ValueError("Use a dedicated materials directory outside the project root or a subdirectory")
        if base.is_file():
            yield base
        else:
            for file in sorted(base.rglob("*")):
                if (not file.is_symlink() and file.is_file() and file.resolve().is_relative_to(base)
                        and not any(s.startswith(".") for s in file.relative_to(base).parts)):
                    yield file


def index_materials(project: Path) -> list[dict]:
    """Extract once per content version. Keep documents off the board and out of prompts."""
    project = project.resolve()
    previous = inventory(project)
    entries = []
    for path in dict.fromkeys(_paths(project)):
        suffix = path.suffix.lower()
        kind = "document" if suffix in _DOCUMENTS else detect_media_type(path)
        if not kind:
            continue
        identity = fingerprint(path)
        cache = project / ".materials" / (identity + suffix + ".json")
        if not cache.exists():
            _write(cache, _extract(path, kind))
        data = json.loads(cache.read_text(encoding="utf-8"))
        entries.append({"path": str(path), "id": identity, "kind": kind,
                        "use": "evidence" if kind == "document" else "asset",
                        "cache": str(cache.relative_to(project)), "parts": len(data.get("parts", [])),
                        "probe": data.get("technical_probe", {}), "risks": data.get("quality_risks", [])})
    if previous:
        prior = {row["id"] for row in previous}
        removed = prior - {row["id"] for row in entries}
        if removed:
            _retire_changed_inputs(project, removed)
    _write(project / "materials.json", {"files": entries})
    return entries


def _retire_changed_inputs(project, removed):
    """Never validate a stale research checkpoint just to retire it."""
    from lib.checkpoint import _archive_revision_stages
    plan = load_plan(project)
    stages = [step.name for step in plan.steps]
    targets = {"compose"}
    research = project / "checkpoint_research.json"
    if "research" in stages and research.exists():
        artifacts = json.loads(research.read_text(encoding="utf-8")).get("artifacts", {})
        if any(item["source"] in removed for item in artifacts.get("evidence_notes", {}).get("findings", [])):
            targets.add("research")
    targets.update(step.name for step in plan.steps if "materials" in step.skills)
    for name in stages:
        if name in targets:
            _archive_revision_stages(project, stages, name, keep="")


def inventory(project):
    path = project / "materials.json"
    return json.loads(path.read_text(encoding="utf-8"))["files"] if path.exists() else []


def _resolve(project, identity):
    entry = next((e for e in inventory(project) if e["id"] == identity), None)
    if not entry or not Path(entry["path"]).is_file() or fingerprint(Path(entry["path"])) != identity:
        raise CheckpointValidationError("Unknown or changed material. Re-index the source")
    path = (project / entry["cache"]).resolve()
    if not path.is_relative_to((project / ".materials").resolve()):
        raise ValueError("Invalid cache reference")
    return path, json.loads(path.read_text(encoding="utf-8"))


def excerpt(project, identity, *, query="", start=0, limit=6):
    """Bounded excerpts and cached host annotations, with original locators."""
    _, data = _resolve(project, identity)
    parts = [row for row in data.get("parts", []) if query.casefold() in row["text"].casefold()]
    return {"notes": data.get("notes", "")[:1200], "matches": len(parts),
            "parts": [{**part, "text": part["text"][:1600]} for part in parts[start:start+min(20, max(0, limit))]]}


def annotate(project, identity, notes):
    """Cache host observations/transcript against the exact media bytes."""
    path, data = _resolve(project, identity)
    _write(path, {**data, "notes": notes})


def validate_findings(project, notes):
    plan = load_plan(project)
    sources = {}
    rows = notes.get("findings") if isinstance(notes, dict) else None
    if not isinstance(rows, list) or not rows:
        raise CheckpointValidationError("Research requires findings")
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                                for k in ("claim", "source", "locator")):
            raise CheckpointValidationError("Missing claim, source or locator")
        if row["source"].startswith(("https://", "http://")):
            if not plan.permissions.allow_web_search:
                raise CheckpointValidationError("Web evidence is outside the approved scope")
        else:
            if row["source"] not in sources:
                sources[row["source"]] = _resolve(project, row["source"])[1]
            data = sources[row["source"]]
            if "parts" in data and not any(p["locator"] == row["locator"] for p in data["parts"]):
                raise CheckpointValidationError("Unknown document locator")
