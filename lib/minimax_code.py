"""MiniMax Code task arguments and receipts. Only the host dispatches tasks."""

from __future__ import annotations

import json
import re
from pathlib import Path

from lib.checkpoint import CheckpointValidationError

_CATALOG = Path(__file__).resolve().parents[1] / "skills/meta/agent-roles.json"
_ROLES = json.loads(_CATALOG.read_text(encoding="utf-8"))


def _scoped(role):
    if role not in _ROLES:
        raise CheckpointValidationError("Unknown MiniMax Code role")
    return f"openmontage:{role}"


def task_arguments(role: str, packet: dict, *, media_index: str | None = None) -> dict:
    """Build a single foreground task from a StageReview packet."""
    name = _scoped(role)
    if not isinstance(packet, dict) or not packet:
        raise CheckpointValidationError("Missing MiniMax Code task packet")
    if role == "om-viewer" and not (
        set(packet) == {"audience", "media"}
        and isinstance(packet["audience"], str) and packet["audience"].strip()
        and isinstance(packet["media"], list) and packet["media"]
        and all(isinstance(alias, str) and re.fullmatch(r"clip-[0-9]{2,}\.[a-z0-9]+", alias)
                for alias in packet["media"])
    ):
        raise CheckpointValidationError("Blind viewing requires only the audience and anonymous media aliases")
    # Native task prompts are text-only. A blind viewer can read an anonymous
    # manifest of local media or timed samples without seeing the project path.
    if media_index is not None:
        if (role != "om-viewer" or not isinstance(media_index, str)
                or not re.fullmatch(r"scratch/om-view-[0-9a-f]{32}/index\.json", media_index)):
            raise CheckpointValidationError("Expected an anonymous MiniMax Code media index")
        packet = {**packet, "media_index": media_index}
    return {
        "agent_name": name,
        "description": _ROLES[role]["description"],
        "prompt": json.dumps(packet, ensure_ascii=False, allow_nan=False),
        "run_in_background": False,
    }


def task_actor(role: str, call: dict, result: dict | str, *, fresh_context: bool) -> dict:
    """Bind a native task result to its actual invocation, never to the child's answer."""
    name = _scoped(role)
    if (fresh_context is not True or not isinstance(call, dict) or call.get("agent_name") != name
            or call.get("run_in_background") is not False):
        raise CheckpointValidationError("Expected a fresh foreground MiniMax Code task for " + name)
    if isinstance(result, dict):
        details = result.get("details")
        if (result.get("tool_name") != "task" or result.get("isError") or not isinstance(details, dict)
                or details.get("status") != "succeeded" or details.get("agent_name") != name
                or details.get("requested_agent_name") != name or details.get("resolved_agent_name") != name):
            raise CheckpointValidationError("Missing successful MiniMax Code task result for " + name)
        session = details.get("sub_session_id")
    else:
        # Some hosts expose only the native text envelope to the coordinator.
        # Never search the answer body for IDs, nested tags or a claimed status.
        match = re.fullmatch(
            r'<task_result(?: task_id="[^"<>]+")? session_id="([^"<>]+)">\n.*\n</task_result>',
            result.strip() if isinstance(result, str) else "", re.DOTALL,
        )
        session = match.group(1) if match else None
    if not isinstance(session, str) or not re.fullmatch(r'[^\s<>"&]+', session):
        raise CheckpointValidationError("Missing MiniMax Code child session ID")
    # A task ID can change on continuation. StageReview rejects reused session IDs.
    return {"id": session, "context": "fresh"}
