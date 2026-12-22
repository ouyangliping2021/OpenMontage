"""Durable production stops across clients and process restarts.

Review rounds and arbitration come from the sealed review records. A small
transactional journal also covers technical failures and concurrent tool calls.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime
import json
import math
from pathlib import Path
import sqlite3
import time
from uuid import uuid4

from lib.checkpoint import CheckpointValidationError
from lib.production_plan import DYNAMIC, Limits, load_plan, manifest_for


class ProductionPaused(CheckpointValidationError):
    """Pause for a user decision. Existing evidence remains available."""


def single_pass(project, marker, *, unit=False):
    # Direct keeps its existing per-unit correction budget, separate from delivery.
    if unit and marker["pipeline_type"] != "auto":
        return False
    return marker["pipeline_type"] in DYNAMIC and load_plan(project).single_pass


def _limits(project, marker):
    pipeline = marker["pipeline_type"]
    if pipeline in DYNAMIC:
        return load_plan(project).limits
    rules = manifest_for(project, pipeline)["orchestration"]
    return Limits(max_revisions=min(2, rules.get("max_revisions_per_stage", 2)),
                  max_send_backs=min(3, rules.get("max_send_backs", 3)),
                  max_cost_usd=rules.get("budget_default_usd", 0),
                  max_minutes=rules.get("max_wall_time_minutes"))


@contextmanager
def _journal(project, *, readonly=False):
    path = project / "execution.sqlite3"
    source = path.resolve().as_uri() + "?mode=ro" if readonly else path
    db = sqlite3.connect(source, timeout=10, uri=readonly)
    try:
        with db:
            if readonly:
                db.execute("BEGIN")
            else:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, kind TEXT, payload TEXT)")
            yield db
    finally:
        db.close()


def _event(db, key, kind, payload):
    db.execute("INSERT OR IGNORE INTO events VALUES (?,?,?)", (key, kind, json.dumps(payload, allow_nan=False)))


def _entries(db, kind):
    return [json.loads(row[0]) for row in db.execute("SELECT payload FROM events WHERE kind=? ORDER BY rowid", (kind,))]


def note_failure(project, checkpoint):
    review = checkpoint.get("review") or {}
    with _journal(project) as db:
        _event(db, review.get("packet_id") or uuid4().hex, "failure", {
            "stage": checkpoint["stage"], "target": review.get("return_to"),
            "issues": sorted(k for k, v in review.get("checks", {}).items() if v["result"] != "pass"),
            "round": review.get("round", 0),
        })


def _meter(db):
    calls = _entries(db, "usage")
    return {"calls": len(calls), "tokens": sum(x["tokens"] for x in calls),
            "cost_usd": round(sum(x["cost"] for x in calls), 8)}


def _remaining(limits, meter, grants, created):
    return {
        "calls": limits.max_calls + sum(g.get("calls", 0) for g in grants) - meter["calls"],
        "tokens": (limits.max_tokens + sum(g.get("tokens", 0) for g in grants)
                   - meter["tokens"]) if limits.max_tokens else None,
        "cost": round(limits.max_cost_usd + sum(g.get("cost", 0) for g in grants) - meter["cost_usd"], 8),
        "minutes": (limits.max_minutes + sum(g.get("minutes", 0) for g in grants)
                    - (time.time() - datetime.fromisoformat(created).timestamp()) / 60)
                   if limits.max_minutes else None,
    }


def _reason(project, stage, limits, failures, grants, remaining, *, new_round=False, finishing=False):
    for key in ("minutes", "tokens", "calls", "cost"):
        if remaining[key] is None or remaining[key] > 0:
            continue
        if remaining[key] == 0 and (key == "cost" or finishing and key in {"tokens", "calls"}):
            continue
        return f"{key} limit reached"

    current = [f for f in failures if f["stage"] == stage]
    counts = Counter((f["stage"], f["target"]) for f in failures if f["target"] and f["target"] != f["stage"])
    additions = [g for g in grants if g["stage"] == stage]
    extra = sum(g.get("revisions", 0) for g in additions)
    folder = project / "reviews" / stage
    rounds = sorted(int(p.name) for p in folder.glob("[0-9]*") if p.name.isdigit())
    last = max(rounds, default=0)
    if len(current) > limits.max_revisions + extra or (new_round and last > limits.max_revisions + extra):
        return f"{stage} revision limit reached"
    if sum(counts.values()) > limits.max_send_backs + sum(g.get("returns", 0) for g in grants):
        return "project send-back limit reached"
    for pair, count in counts.items():
        if count > limits.max_pair_returns + sum(g.get("returns", 0) for g in grants
                                                  if g["stage"] == pair[1]):
            return f"{pair[0]} → {pair[1]} send-back limit reached"
    arbitration = folder / str(last) / "arbitration.json"
    if arbitration.is_file() and json.loads(arbitration.read_text())["action"] == "escalate":
        if not any(g["round"] == last and g.get("revisions") for g in additions):
            return f"{stage} arbitration escalated to user"
    if len(current) >= 2 and current[-1]["issues"] and current[-1]["round"] == last:
        if set(current[-1]["issues"]) & set(current[-2]["issues"]) and not arbitration.exists():
            if not any(g["round"] == last and g.get("revisions") for g in additions):
                return f"{stage} repeated failed criterion requires arbitration or user decision"
    return None


def status(project: Path, stage: str, *, new_round=False, finishing=False) -> dict:
    marker = json.loads((project / "project.json").read_text())
    limits = _limits(project, marker)
    if (project / "execution.sqlite3").exists():
        with _journal(project, readonly=True) as db:
            failures, grants = _entries(db, "failure"), _entries(db, "grant")
            meter = _meter(db)
    else:
        failures, grants, meter = [], [], {"calls": 0, "tokens": 0, "cost_usd": 0}
    remaining = _remaining(limits, meter, grants, marker["created_at"])
    reason = _reason(project, stage, limits, failures, grants, remaining, new_round=new_round, finishing=finishing)
    if not reason and single_pass(project, marker):
        reviewed = project / "reviews" / stage
        # Author revisions happen before a submission. A new independent pass
        # requires a recorded user decision, even after a restart or send-back.
        rounds = [int(p.name) for p in reviewed.glob("[0-9]*") if p.name.isdigit()]
        last = max(rounds, default=0)
        if last and not any(g["stage"] == stage and g["round"] == last and g.get("revisions")
                            for g in grants):
            if new_round or (reviewed / str(last) / "retired").exists() or any(
                    f["stage"] == stage and f["round"] == last for f in failures):
                reason = f"{stage} single review pass used. Resume saved records or pause for user direction"
    return {**meter, "remaining": remaining, "failures": len(failures),
            "send_backs": sum(bool(f["target"]) and f["target"] != f["stage"] for f in failures),
            "paused": reason}


def check_start(project: Path, stage: str, *, resume=False, new_round=False):
    path = project / "project.json"
    if not path.exists():
        return
    marker = json.loads(path.read_text())
    if marker.get("review_mode") != "multi-agent" or not (marker.get("plan_id") or marker.get("enforce_limits")):
        return
    cp = project / f"checkpoint_{stage}.json"
    state = json.loads(cp.read_text()).get("status") if cp.is_file() else None
    if not resume and not new_round and state == "awaiting_human":
        raise ProductionPaused(f"{stage} awaiting human approval")
    # Saving the last permitted result is allowed. Overruns, time limits and
    # review stops still apply even when the call count is exactly exhausted.
    finishing = resume and state in {"in_progress", "awaiting_human"}
    reason = status(project, stage, new_round=new_round, finishing=finishing)["paused"]
    if reason:
        raise ProductionPaused(reason)


def check_arbitration(project, stage):
    marker = json.loads((project / "project.json").read_text())
    limits = _limits(project, marker)
    if not (marker.get("plan_id") or marker.get("enforce_limits")):
        return
    if len(list((project / "reviews" / stage).glob("*/arbitration.json"))) >= limits.max_arbitrations:
        raise ProductionPaused(f"{stage} arbitration limit reached. Request a user decision")


def authorize_extension(project, stage, *, user_decision, **extra):
    """Record an explicit, bounded user extension. Never clear counters or pass work."""
    if not isinstance(user_decision, str) or not user_decision.strip() or not extra:
        raise ValueError("A user decision with explicit increases is required")
    for key, value in extra.items():
        if (key not in {"minutes", "tokens", "calls", "cost", "revisions", "returns"}
                or type(value) not in (int, float) or not math.isfinite(value) or value <= 0
                or key not in {"minutes", "cost"} and type(value) is not int):
            raise ValueError("Invalid increase")
    folder = project / "reviews" / stage
    last = max((int(p.name) for p in folder.glob("[0-9]*") if p.name.isdigit()), default=0)
    with _journal(project) as db:
        _event(db, uuid4().hex, "grant", {**extra, "stage": stage, "round": last,
                                        "decision": user_decision, "time": time.time()})


def reserve(project, stage, *, cost=0., tokens=0, label="host", task_id=None, attempt=1):
    """Reserve before a tool or delegated call. Keep reservations on interruption."""
    if type(tokens) is not int or tokens < 0 or type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
        raise ValueError("Invalid usage")
    if task_id is not None and (not isinstance(task_id, str) or not task_id.strip()):
        raise ValueError("Invalid task ID")
    if type(attempt) is not int or attempt < 1:
        raise ValueError("Invalid attempt")
    marker = json.loads((project / "project.json").read_text())
    role = label.removeprefix("openmontage:") if isinstance(label, str) else ""
    assessment = role in {"om-criteria", "om-viewer", "om-reviewer", "om-arbiter"}
    # Reject unscheduled delivery work before opening or charging the journal.
    plan = load_plan(project) if marker["pipeline_type"] in DYNAMIC else None
    if plan and assessment:
        if role == "om-viewer":
            scheduled = stage == "compose" and plan.blind_review
        else:
            scheduled = stage != "compose" or plan.final_review
        if not scheduled:
            raise ProductionPaused(f"Plan does not dispatch {role} at {stage}")
    limits = plan.limits if plan else _limits(project, marker)
    key = uuid4().hex
    with _journal(project) as db:
        grants = _entries(db, "grant")
        if not isinstance(stage, str) or not stage or "/" in stage or "\\" in stage:
            raise ValueError("Invalid stage")
        checkpoint = project / f"checkpoint_{stage}.json"
        if checkpoint.is_file() and json.loads(checkpoint.read_text()).get("status") == "awaiting_human":
            raise ProductionPaused(f"{stage} awaiting human approval")
        # Serialize role claims in the same immediate transaction as cost
        # reservations. A different task ID or retry counter is not a new role.
        claim = None
        if plan and plan.single_pass and (assessment or plan.mode == "auto" and role.startswith("om-unit:")):
            epoch = sum(1 for g in grants if g["stage"] == stage and g.get("revisions"))
            claim = [stage, role, epoch]
            if any(row.get("claim") == claim for row in _entries(db, "usage")):
                raise ProductionPaused(f"{role} already dispatched. Recover its result; do not redispatch")
        if task_id and any(row.get("task_id") == task_id and row["stage"] == stage
                           and row.get("attempt") == attempt for row in _entries(db, "usage")):
            raise ProductionPaused("Task attempt already reserved. Check its result before retrying")
        remaining = _remaining(limits, _meter(db), grants, marker["created_at"])
        reason = _reason(project, stage, limits, _entries(db, "failure"), grants, remaining)
        if label == "om-arbiter" and reason and "requires arbitration" in reason:
            check_arbitration(project, stage)
            reason = None
        if reason or cost > remaining["cost"] or remaining["tokens"] is not None and tokens > remaining["tokens"]:
            raise ProductionPaused(reason or "Estimated call exceeds remaining budget")
        _event(db, key, "usage", {"tokens": tokens, "cost": cost, "label": label, "stage": stage,
                                  "reserved_tokens": tokens, "reserved_cost_usd": cost,
                                  "task_id": task_id, "attempt": attempt, "claim": claim})
    return key


def settle(project, key, *, cost=None, tokens=None, model=None, input_tokens=None,
           cached_input_tokens=None, output_tokens=None, audio_tokens=None, image_tokens=None):
    """Record each reported total once. Retain outstanding holds for late receipts."""
    with _journal(project) as db:
        row = db.execute("SELECT payload FROM events WHERE kind='usage' AND id=?", (key,)).fetchone()
        if not row:
            raise ValueError("Unknown reservation")
        usage = json.loads(row[0])
        if (usage.get("settled") or cost is not None and "actual_cost_usd" in usage
                or tokens is not None and "actual_tokens" in usage):
            raise ValueError("Already settled")
        if cost is not None:
            if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
                raise ValueError("Invalid cost")
            usage["cost"] = usage["actual_cost_usd"] = cost
        if tokens is not None:
            if type(tokens) is not int or tokens < 0:
                raise ValueError("Invalid token count")
            usage["tokens"] = usage["actual_tokens"] = tokens
        if model is not None:
            if not isinstance(model, str) or not model.strip():
                raise ValueError("Invalid model")
            usage["model"] = model
        # The provider's total is authoritative. Cache and modality counters
        # can overlap input/output and must never be added to that total.
        components = {"input_tokens": input_tokens, "cached_input_tokens": cached_input_tokens,
                      "output_tokens": output_tokens, "audio_tokens": audio_tokens,
                      "image_tokens": image_tokens}
        for field, count in components.items():
            if count is not None:
                if type(count) is not int or count < 0:
                    raise ValueError(f"Invalid {field}")
                if field in usage and usage[field] != count:
                    raise ValueError(f"Conflicting {field}")
                usage[field] = count
        lower_bound = max(usage.get(field, 0) for field in components)
        if "actual_tokens" in usage and usage["actual_tokens"] < lower_bound:
            raise ValueError("Total smaller than a reported token component")
        usage["tokens"] = max(usage["tokens"], lower_bound)
        usage["settled"] = (
            ("actual_cost_usd" in usage or usage["cost"] == 0)
            and ("actual_tokens" in usage or usage["tokens"] == 0)
            and ("actual_cost_usd" in usage or "actual_tokens" in usage)
        )
        db.execute("UPDATE events SET payload=? WHERE id=?", (json.dumps(usage), key))


def usage_report(project: Path, *, details=False):
    """Expose held budget separately from reported usage, even after a stop."""
    if not (project / "project.json").is_file():
        raise ValueError("Unknown project")
    rows = []
    if (project / "execution.sqlite3").exists():
        with _journal(project, readonly=True) as db:
            rows = [{**json.loads(payload), "reservation_id": key} for key, payload in db.execute(
                "SELECT id, payload FROM events WHERE kind='usage' ORDER BY rowid")]
    stages = {}
    for row in rows:
        stages.setdefault(row["stage"], []).append(row)

    def summarize(calls):
        def known_total(field):
            values = [c[field] for c in calls if field in c]
            return round(sum(values), 8) if values else None

        return {"calls": len(calls), "unsettled": sum(not c.get("settled") for c in calls),
                "budget_tokens": sum(c["tokens"] for c in calls),
                "budget_cost_usd": round(sum(c["cost"] for c in calls), 8),
                "reported_tokens": known_total("actual_tokens"),
                "reported_cost_usd": known_total("actual_cost_usd"),
                "unknown_tokens_calls": sum("actual_tokens" not in c for c in calls),
                "unknown_cost_calls": sum("actual_cost_usd" not in c for c in calls)}

    report = {**summarize(rows), "stages": {s: summarize(calls) for s, calls in stages.items()}}
    if details:
        report["receipts"] = [{**row, "settled": bool(row.get("settled")),
                               "actual_tokens": row.get("actual_tokens"),
                               "actual_cost_usd": row.get("actual_cost_usd")} for row in rows]
    return report
