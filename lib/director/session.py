"""Small handoffs and wall times for Direct operations, independent of approval receipts."""

import json
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from lib.artwork import _local
from lib.execution_limits import _entries, _event, _journal
from lib.visual_workflow import _read, _write

from .contracts import HostUsage


def measured(project, op, key, start, execute, *, review=None):
    result = {}
    ok = False
    stats = {}
    try:
        result = execute()
        stats = result.pop("incremental", {})
        ok = result.get("ok", True)
        if not ok:
            stats["error"] = result.get("error", "Validation failed")[:600]
        if result.get("blocked_by"):
            stats["blocked_by"] = result["blocked_by"]
        if review is not None:
            stats.update(verdict=review["accepted"], scope=review["scope"])
        if op == "preview":
            for field in ("compile_seconds", "render_seconds"):
                if field in result:
                    stats[field] = result[field]
        return result
    except Exception as exc:
        stats["error"] = str(exc)[:600]
        stats["error_type"] = type(exc).__name__
        if hasattr(exc, "director_proof"):
            stats.update(published=exc.director_proof, failed_phase="next_step")
        raise
    finally:
        elapsed = perf_counter() - start
        row = dict(
            operation=op,
            scene=key,
            seconds=round(elapsed, 5),
            ok=ok,
            ended_at=datetime.now(timezone.utc).isoformat(),
        )
        row.update(stats)
        if result.get("next"):
            row["next"] = result["next"]
        elif result.get("status") == "completed":
            row["next"] = "completed"
        with _journal(project) as db:
            _event(db, uuid4().hex, "director_time", row)
        if _local(project, "artifacts/film.json").is_file():
            _write(_local(project, "artifacts/director/summary.json"), summary(project))


def record_usage(project, film, data):
    usage = HostUsage.model_validate(data)
    if usage.scene and usage.scene not in {s.id for s in film.scenes}:
        raise ValueError("Unknown scene for host usage")
    key = "director_host:" + usage.event_id
    row = usage.model_dump()
    with _journal(project) as db:
        prior = db.execute("SELECT payload FROM events WHERE id=?", (key,)).fetchone()
        if prior and json.loads(prior[0]) != row:
            raise ValueError("Host event ID already used with different counters")
        _event(db, key, "director_host", row)
    result = summary(project)
    _write(_local(project, "artifacts/director/summary.json"), result)
    return result["host"]


def _totals(events):
    return dict(
        calls=len(events),
        **{
            k: sum(e[k] for e in events)
            for k in ("input_tokens", "cached_input_tokens", "output_tokens", "seconds")
        },
    )


def summary(project):
    rows, host = [], []
    if (project / "execution.sqlite3").exists():
        with _journal(project, readonly=True) as db:
            rows = _entries(db, "director_time")
            host = _entries(db, "director_host")
    stages = {}
    for row in rows:
        group = stages.setdefault(row["operation"], dict(calls=0, failures=0, seconds=0.0))
        group["calls"] += 1
        group["failures"] += int(not row["ok"])
        group["seconds"] = round(group["seconds"] + row["seconds"], 5)
    film = _read(_local(project, "artifacts/film.json"))
    keys = [scene["id"] for scene in film["scenes"]]
    pending = [k for k in keys if not _local(project, f"artifacts/scenes/{k}/design.json").is_file()]
    elapsed = 0
    if rows:
        elapsed = (
            datetime.fromisoformat(rows[-1]["ended_at"]) - datetime.fromisoformat(rows[0]["ended_at"])
        ).total_seconds() + rows[0]["seconds"]
    per_scene = {}
    for key in keys:
        local = [r for r in rows if r["scene"] == key]
        per_scene[key] = dict(
            tool_seconds=round(sum(r["seconds"] for r in local), 4),
            designs=sum(r["ok"] and r["operation"] in ("repair", "design") for r in local),
            host=_totals([r for r in host if r["scene"] == key]) if host else None,
        )
    return dict(
        elapsed_seconds=round(elapsed, 4),
        host=_totals(host) if host else None,
        host_by_operation={
            k: _totals([r for r in host if r["operation"] == k])
            for k in sorted({r["operation"] for r in host})
        },
        per_scene=per_scene,
        last_errors=[r for r in rows if not r["ok"]][-4:],
        scenes=len(keys),
        designed=len(keys) - len(pending),
        missing=pending[:10],
        last_next=next((r["next"] for r in reversed(rows) if "next" in r), None),
        stages=stages,
        tool_seconds=round(sum(r["seconds"] for r in rows), 5),
        recent=rows[-4:],
    )


def query(project, key, node=None):
    design = _local(project, f"artifacts/scenes/{key}/design.json")
    data = dict(scene=key, saved=design.is_file())
    study = _local(project, "artifacts/research/landmark_features.json")
    if study.exists():
        data["features"] = [
            {k: r[k] for k in ("subject", "feature", "treatment", "source", "assumption")}
            for r in _read(study)
            if r["scene"] == key
        ][:12]
    brief = _local(project, "artifacts/direction/creative_brief.json")
    if brief.exists() and (story := _read(brief).get("story")):
        data["story_beat"] = next((b for b in story["beats"] if b["scene"] == key), None)
        data["connections"] = [c for c in story["connections"] if key in (c["outgoing"], c["incoming"])]
        data["motifs"] = [
            (m["id"], m["appearances"][key]) for m in story["motifs"] if key in m["appearances"]
        ]
    color = _local(project, "artifacts/art_direction/color_script.json")
    if color.exists():
        grade = _read(color)["scenes"].get(key)
        if grade:
            data.update(
                background=grade["background"],
                focus=grade["focus"],
                fills=list(grade["fills"].items())[:16],
            )
    style = _local(project, "artifacts/art_direction/style_bible.json")
    if style.exists():
        data["palette"] = _read(style)["palette"]
    if node and not design.is_file():
        raise ValueError("Submit the scene before querying a node")
    if not design.is_file():
        return data
    draft = _read(design)
    nodes = draft["art"]["nodes"]
    beats = draft["staging"]["beats"]
    data.update(
        bytes=design.stat().st_size,
        nodes=len(nodes),
        events=len(draft["events"]["steps"]),
        beats=[(b["at"], b["focus"]) for b in beats[:24]],
        manual_shots=[s["start"] for s in draft["layout"].get("shots", [])[:24]],
    )
    if node:
        if node not in nodes:
            raise ValueError("Unknown node")
        n = nodes[node]
        data["node"] = dict(
            id=node,
            layer=n.get("layer", "middle"),
            parent=n.get("parent"),
            placement=draft["layout"]["placements"][node],
            parts=len(n["parts"]),
            materials=sorted({p["material"] for p in n["parts"]})[:16],
        )
    else:
        data["first_nodes"] = list(nodes)[:20]
    return data
