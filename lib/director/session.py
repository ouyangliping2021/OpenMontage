"""Small handoffs and wall times for Direct operations, independent of approval receipts."""

from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from lib.artwork import _local
from lib.execution_limits import _entries, _event, _journal
from lib.visual_workflow import _read, _write


def measured(project, op, key, start, execute):
    result = {}
    ok = False
    stats = {}
    try:
        result = execute()
        stats = result.pop("incremental", {})
        ok = result.get("ok", True)
        return result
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


def summary(project):
    rows = []
    if (project / "execution.sqlite3").exists():
        with _journal(project, readonly=True) as db:
            rows = _entries(db, "director_time")
    stages = {}
    for row in rows:
        group = stages.setdefault(row["operation"], dict(calls=0, failures=0, seconds=0.0))
        group["calls"] += 1
        group["failures"] += int(not row["ok"])
        group["seconds"] = round(group["seconds"] + row["seconds"], 5)
    film = _read(_local(project, "artifacts/film.json"))
    keys = [scene["id"] for scene in film["scenes"]]
    pending = [k for k in keys if not _local(project, f"artifacts/scenes/{k}/design.json").is_file()]
    return dict(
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
