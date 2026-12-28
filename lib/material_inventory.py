"""Local, content-addressed material index. Never follow links inside an input tree."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from zipfile import ZipFile

from lib.file_digest import fingerprint
from lib.checkpoint import CheckpointValidationError
from lib.material_analysis import INCLUDE, ROLES, analyze_media, classify, transcribe_local
from lib.production_plan import PLAN, digest, load_plan
from lib.source_media_review import detect_media_type, _probe_image

_DOCUMENTS = {".txt", ".md", ".csv", ".pdf", ".docx", ".xlsx"}
_MAX_CHARS = 2_000_000


def _write(path: Path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, encoding="utf-8", delete=False) as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(f.name, path)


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


@contextmanager
def _exclusive(project):
    """Serialize CLI refreshes and board decisions across local processes."""
    folder = project / ".materials"
    if folder.is_symlink():
        raise ValueError("Expected a project-local cache")
    folder.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(folder / "lock.sqlite3", timeout=10)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield
    finally:
        db.close()


def _paths(project, roots):
    for root in roots:
        base = Path(root).resolve(strict=True)
        if base == project or project.is_relative_to(base) or base.is_relative_to(project / ".materials"):
            raise ValueError("Use a dedicated source folder")
        if base.is_file():
            yield base
        else:
            for file in sorted(base.rglob("*")):
                if (not file.is_symlink() and file.is_file() and file.resolve().is_relative_to(base)
                        and not any(s.startswith(".") for s in file.relative_to(base).parts)):
                    yield file


def _catalog(project):
    path = project / "materials.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"files": []}


def _kind(path):
    return "document" if path.suffix.lower() in _DOCUMENTS else detect_media_type(path)


def _entry(project, path, identity, kind, previous, aliases, unresolved):
    cache = project / ".materials" / (identity + path.suffix.lower() + ".json")
    preview = cache.parent / (identity + ".jpg")
    row = {"path": str(path), "id": identity, "kind": kind, "aliases": aliases, "confirmed": False,
           "version": previous.get("version", 0)}
    try:
        if kind == "unknown":
            raise ValueError("Unsupported format")
        if cache.is_file():
            data = json.loads(cache.read_text(encoding="utf-8"))
        else:
            data = _extract(path, kind)
        if kind != "document" and ("features" not in data or not preview.is_file()):
            analyze_media(path, kind, data, preview)
            _write(cache, data)
        elif not cache.is_file():
            _write(cache, data)
        role, tags = classify([path.name, *[Path(n).name for n in aliases]], kind, data, unresolved)
        if previous.get("decision") or previous.get("suggestion"):
            role = previous.get("decision") or previous["suggestion"]
            row.update({k: previous[k] for k in ("confirmed", "decision", "suggestion") if k in previous})
        row.update(cache=str(cache.relative_to(project)), parts=len(data.get("parts", [])),
                   probe=data.get("technical_probe", {}), risks=data.get("quality_risks", []),
                   features=data.get("features", {}), tags=tags, role=role,
                   use="evidence" if role == "evidence" else "asset" if role in INCLUDE else role)
    except Exception as exc:
        # Parser libraries use unrelated exception classes. Never expose paths or
        # extracted document text in the public error string.
        reason = "Unsupported file type" if kind == "unknown" else "Unreadable file or no extractable content"
        row.update(role="invalid", use="invalid", parts=0, probe={}, tags=[],
                   risks=[reason], error=type(exc).__name__)
    return row


def index_materials(project: Path, roots=None) -> list[dict]:
    """Index designated files once per content version, keeping aliases and decisions."""
    project = project.resolve()
    plan = load_plan(project) if (project / PLAN).exists() else None
    with _exclusive(project):
        snapshot = _catalog(project)
        if plan:
            if roots is not None and [str(Path(p).resolve()) for p in roots] != plan.materials:
                raise ValueError("Frozen material roots cannot change")
            roots = plan.materials
        roots = [str(Path(p).resolve()) for p in (roots if roots is not None else snapshot.get("roots", []))]
        previous = {row["id"]: row for row in snapshot["files"]}
        groups = {}
        for path in dict.fromkeys(_paths(project, roots)):
            try:
                identity = fingerprint(path)
            except OSError:
                identity = digest(["unreadable", str(path)])
            groups.setdefault(identity, []).append(path)
        entries = []
        for identity, paths in groups.items():
            path = next((p for p in paths if _kind(p)), paths[0])
            aliases = [str(p) for p in paths if p != path]
            row = _entry(project, path, identity, _kind(path) or "unknown", previous.get(identity, {}),
                         aliases, plan.unresolved_media if plan else "review")
            entries.append(row)
        current = {row["id"]: row for row in entries}
        changed = {key for key, old in previous.items() if key not in current or
                   old.get("role") != current[key]["role"] or old["path"] != current[key]["path"]}
        if changed:
            _retire_changed_inputs(project, changed)
        _write(project / "materials.json", {"files": entries, "roots": roots})
        return entries


def set_role(project, identity, role, *, confirmed, version):
    """An optimistic update changes usage metadata only. Never move an original."""
    if role not in ROLES or role == "invalid" or type(confirmed) is not bool or type(version) is not int:
        raise ValueError("Invalid material decision")
    if role == "pending" and confirmed:
        raise ValueError("Choose a role before confirming")
    with _exclusive(project):
        snapshot = _catalog(project)
        row = next((item for item in snapshot["files"] if item["id"] == identity), None)
        if not row or row.get("role") == "invalid":
            raise ValueError("Unavailable material")
        if version != row.get("version", 0):
            raise CheckpointValidationError("Material was updated. Refresh before saving")
        if role == "audio" and not row.get("features", {}).get("has_audio"):
            raise ValueError("An audio or video file is required")
        if role in {"footage", "brand"} and row["kind"] not in {"image", "video"}:
            raise ValueError("An image or video is required")
        if role == "evidence" and row["kind"] == "unknown":
            raise ValueError("Unsupported evidence")
        _resolve(project, identity, allow_excluded=True)
        if (role, confirmed) != (row.get("role"), row.get("confirmed")):
            _retire_changed_inputs(project, {identity})
        row.update(role=role, decision=role, confirmed=confirmed, version=version+1,
                   use="asset" if role in INCLUDE else role)
        _write(project / "materials.json", snapshot)
    return row


def describe(project, identity, text, *, suggestion=None):
    """Host observations are private. They cannot approve a file or replace user decisions."""
    if not text.strip() or len(text) > 4000 or suggestion is not None and suggestion not in ROLES[:-1]:
        raise ValueError("Expected a short description and a valid role")
    with _exclusive(project):
        snapshot = _catalog(project)
        path, data = _resolve(project, identity)
        row = next(item for item in snapshot["files"] if item["id"] == identity)
        data["description"] = text
        _, tags = classify([Path(row["path"]).name], row["kind"], data)
        row.update(tags=tags, version=row.get("version", 0)+1)
        if suggestion and not row.get("decision"):
            if suggestion != row.get("role"):
                _retire_changed_inputs(project, {identity})
            row.update(role=suggestion, suggestion=suggestion, use="asset" if suggestion in INCLUDE else suggestion)
        _write(path, data)
        _write(project / "materials.json", snapshot)
    return row


def _transcription_key(model):
    # A model can be replaced in place. Include the inference settings and
    # relevant local files without writing their paths into the media index.
    folder = Path(model).resolve()
    files = ("model.bin", "config.json", "tokenizer.json", "preprocessor_config.json",
             "vocabulary.txt", "vocabulary.json")
    return digest(["faster-whisper:cpu:int8:vad:v1", str(folder),
                   {f: fingerprint(folder / f) for f in files if (folder / f).is_file()}])


def transcribe(project, identity, model):
    """Store timecoded speech locally, with reuse across rescans."""
    entry = next((e for e in inventory(project) if e["id"] == identity), None)
    if not entry or not entry.get("features", {}).get("has_audio"):
        raise ValueError("Expected an audio stream")
    _, data = _resolve(project, identity)
    key = _transcription_key(model)
    if data.get("parts") and data.get("transcription_key") == key:
        return len(data["parts"])
    parts = transcribe_local(Path(entry["path"]), Path(model))
    if not parts:
        raise ValueError("No speech detected")
    with _exclusive(project):
        path, data = _resolve(project, identity)
        if data.get("parts") and data["parts"] != parts:
            _retire_changed_inputs(project, {identity})
        _write(path, {**data, "parts": parts, "transcription_key": key})
    index_materials(project)
    return len(parts)


def material_summary(project, plan=None):
    return _summary(inventory(project), plan)


def _summary(entries, plan):
    counts = Counter(e.get("role", "pending") for e in entries)
    usable = Counter(e["role"] for e in entries if e.get("confirmed") and e.get("role") in INCLUDE)
    usable["evidence"] = counts["evidence"]
    usable["reference"] = counts["reference"]
    gaps = [role for role in (plan.material_needs if plan else []) if not usable[role]]
    if plan and plan.materials and plan.method in {"provided_assets", "code_with_assets"} and not plan.material_needs:
        if not usable["footage"] and not usable["brand"] and not gaps:
            gaps.append("visual material")
    return {"unique": len(entries), "roles": dict(counts), "duplicates": sum(len(e.get("aliases", [])) for e in entries),
            "confirmed": sum(bool(e.get("confirmed")) for e in entries),
            "needs_review": sum(not e.get("confirmed") and e.get("role") in INCLUDE | {"pending"} for e in entries),
            "gaps": gaps}


def approved_media_digest(project):
    return digest(sorted((item["id"], item["role"]) for item in inventory(project)
                         if item.get("confirmed") and item.get("role") in INCLUDE))


def public_materials(project):
    """Only local filenames, derived observations and decisions belong on Backlot."""
    return [{**{k: e[k] for k in ("id", "kind", "tags", "role", "confirmed", "version", "parts", "features")
                if k in e}, "name": Path(e["path"]).name, "copies": len(e.get("aliases", [])),
             "role": e.get("role", "pending"), "risks": e.get("risks", []) if "role" in e else []}
            for e in inventory(project)]


def _retire_changed_inputs(project, removed):
    """Never validate a stale research checkpoint just to retire it."""
    if not (project / PLAN).is_file():
        # Fixed manifests have no declared material dependencies. Retire the
        # affected asset step and later approvals on a changed media decision.
        if (project / "project.json").is_file():
            from lib.checkpoint import _archive_revision_stages, get_pipeline_stages
            meta = json.loads((project / "project.json").read_text())
            if meta.get("review_mode") == "multi-agent":
                stages = get_pipeline_stages(meta["pipeline_type"], project)
                target = next((s for s in stages if s in {"assets", "edit", "compose"}), None)
                if target:
                    _archive_revision_stages(project, stages, target, keep="")
        return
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
    return _catalog(project)["files"]


def _resolve(project, identity, *, allow_excluded=False):
    entry = next((e for e in inventory(project) if e["id"] == identity), None)
    return _resolve_entry(project, entry, allow_excluded=allow_excluded)


def _resolve_entry(project, entry, *, allow_excluded=False):
    if not entry or not Path(entry["path"]).is_file() or fingerprint(Path(entry["path"])) != entry["id"]:
        raise CheckpointValidationError("Unknown or changed material. Re-index the source")
    if entry.get("role") == "invalid" or entry.get("role") == "excluded" and not allow_excluded:
        raise CheckpointValidationError("Material unavailable for use")
    path = (project / entry["cache"]).resolve()
    if (project / ".materials").is_symlink() or not path.is_relative_to(project.resolve() / ".materials"):
        raise ValueError("Invalid cache reference")
    return path, json.loads(path.read_text(encoding="utf-8"))


def excerpt(project, identity, *, query="", start=0, limit=6):
    """Bounded excerpts and cached host annotations, with original locators."""
    _, data = _resolve(project, identity)
    parts = [row for row in data.get("parts", []) if query.casefold() in row["text"].casefold()]
    return {"description": data.get("description", "")[:1200], "notes": data.get("notes", "")[:1200], "matches": len(parts),
            "parts": [{**part, "text": part["text"][:1600]} for part in parts[start:start+min(20, max(0, limit))]]}


def annotate(project, identity, notes):
    """Cache host observations/transcript against the exact media bytes."""
    with _exclusive(project):
        path, data = _resolve(project, identity)
        _write(path, {**data, "notes": notes})


def _catalog_version(project):
    # Every writer atomically replaces materials.json. A batch must not pass
    # after a concurrent decision has revoked access to one of its inputs.
    try:
        stat = (project / "materials.json").stat()
    except FileNotFoundError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size


def _require_current(project, version):
    if _catalog_version(project) != version:
        raise CheckpointValidationError("Material decisions changed during verification. Retry with the current index")


def validate_findings(project, notes):
    plan = load_plan(project)
    sources = {}
    version = _catalog_version(project)
    entries = {item["id"]: item for item in inventory(project)}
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
            entry = entries.get(row["source"])
            if not entry or entry.get("role", "evidence") != "evidence":
                raise CheckpointValidationError("Research requires an evidence source")
            if row["source"] not in sources:
                sources[row["source"]] = _resolve_entry(project, entry)[1]
            data = sources[row["source"]]
            if "parts" in data and not any(p["locator"] == row["locator"] for p in data["parts"]):
                raise CheckpointValidationError("Unknown document locator")
    _require_current(project, version)


def inspection_packet(project, identity):
    """Bound the private handoff. A client can attach just the preview to a vision task."""
    row = next((e for e in inventory(project) if e["id"] == identity), None)
    if not row or row.get("role") in {"invalid", "excluded"}:
        raise ValueError("Material unavailable")
    packet = excerpt(project, identity, limit=3)
    packet["name"] = Path(row["path"]).name
    packet["instruction"] = (
        "Inspect the attached preview and original evidence. Report the subject, usable details, "
        "uncertainties and time ranges. Suggest one role. Never infer clearance.")
    packet.update({k: row.get(k) for k in ("id", "kind", "role", "tags", "features", "risks", "confirmed")})
    preview = project / ".materials" / (identity + ".jpg")
    if preview.is_file():
        packet["preview"] = str(preview)
    return packet


def verify_materials(project, plan):
    """Configured, required roles must be present before final submission."""
    if not plan.materials and not plan.material_needs:
        return
    version = _catalog_version(project)
    entries = inventory(project)
    gaps = _summary(entries, plan)["gaps"]
    if gaps:
        raise CheckpointValidationError("Missing or unconfirmed materials: " + ", ".join(gaps))
    for entry in entries:
        if entry.get("confirmed") and entry.get("role") in INCLUDE:
            _resolve_entry(project, entry)
    _require_current(project, version)


def check_media_inputs(project, name, inputs):
    """Never substitute reference, pending or excluded media for approved footage."""
    if not (project / "materials.json").exists():
        return
    version = _catalog_version(project)
    entries = {str(Path(p).resolve()): row for row in inventory(project)
               for p in [row["path"], *row.get("aliases", [])]}
    inspect_only = name in {"audio_probe", "frame_sampler", "scene_detect", "transcriber", "video_analyzer",
                            "shot_analyzer", "motion_analyzer", "composition_analyzer", "palette_analyzer",
                            "revision_compare"}
    def visit(value):
        if isinstance(value, dict):
            for item in value.values():
                visit(item)
        elif isinstance(value, (tuple, list)):
            for item in value:
                visit(item)
        elif isinstance(value, (str, Path)) and value and len(str(value)) < 4096 and "\0" not in str(value):
            try:
                path = Path(value).resolve()
            except (OSError, RuntimeError):
                return
            row = entries.get(str(path))
            if row:
                role = row.get("role")
                if role in {"excluded", "invalid"} or not inspect_only and (
                        role not in INCLUDE or not row.get("confirmed")):
                    raise PermissionError(f"Material is not cleared for {name}: {path.name}")
                if not path.is_file() or fingerprint(path) != row["id"]:
                    raise PermissionError("Changed material. Refresh before use")
    visit(inputs)
    _require_current(project, version)
