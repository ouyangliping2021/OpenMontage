"""Revision-bound review questions. Measurements can request review but cannot approve it."""

import re

from lib.artwork import _local
from lib.visual_workflow import _read


def questions(audit, edits, continuity=()):
    checks = []
    flags = {round(c["at"], 6) for c in continuity if c["check"]}
    for i, cut in enumerate(edits):
        reasons = list(cut["checks"])
        if round(cut["at"], 6) in flags:
            reasons.append("Inspect both decoded sides for color and focus continuity")
        if reasons:
            checks.append({"id": f"cut-{i + 1}", "at": round(cut["at"], 6), "reasons": reasons})
    for i, note in enumerate(audit["warnings"]):
        checks.append(dict(id=f"audit-{i + 1}", **note))
    return checks


def review_requirements(project, scope):
    root = "artifacts/storyboard/"
    audit = _read(_local(project, root + "camera_audit.json"))
    directory = "artifacts/review/" if scope == "cut" else root
    return audit["facts"], _read(_local(project, directory + "checks.json"))


def validate_review(project, row, film, brief):
    promo = film.director_profile == "promo"
    if row.scope == "blind":
        first = row.first_viewing
        if not promo or not first or first.reviewer.strip().casefold() == brief["author"].strip().casefold():
            raise ValueError("First viewing requires a separate reviewer and unprompted recall")
        if row.facts or row.assessment or row.decisions:
            raise ValueError("Keep the first viewing separate from production evidence")
        return
    if row.first_viewing:
        raise ValueError("First viewing is only accepted at the blind gate")
    if row.scope not in ("animatic", "cut"):
        if row.decisions or row.facts or row.assessment:
            raise ValueError("Film evidence belongs in a whole-film review")
        return
    facts, items = review_requirements(project, row.scope)
    if row.facts and row.facts.model_dump() != facts:
        raise ValueError(f"Review counts disagree with the sequence: {facts}")
    if row.scope == "cut" and row.accepted:
        if not row.facts:
            raise ValueError(f"Verify shots, caption nodes and narration sections: {facts}")
        if promo and not row.assessment:
            raise ValueError(
                "Compare blind recall with the brief and assess art, editing, technical and audience results"
            )
        # Compare explicit totals only. A timecoded note may mention a
        # subset or refer to a single ordinal such as "第 2 条字幕".
        totals = {
            "captions": r"条字幕|caption nodes?",
            "shots": r"个镜头|shots?",
            "sections": r"段旁白|narration sections?",
        }
        for field, units in totals.items():
            pattern = rf"(?:全片(?:共有?|有)?|总计|共计?|合计|核对了|total of|in total)\s*(\d+)\s*(?:{units})"
            for number in re.findall(pattern, row.observation, flags=re.IGNORECASE):
                if int(number) != facts[field]:
                    label = {"captions": "Caption", "shots": "Shot", "sections": "Section"}[field]
                    raise ValueError(f"{label} count in observation disagrees with the design")
    if row.assessment and row.scope != "cut":
        raise ValueError("Assess the creative result after final playback")
    needed = {item["id"] for item in items}
    provided = {item.check for item in row.decisions}
    if len(provided) != len(row.decisions) or provided - needed:
        raise ValueError("Use distinct check IDs from the current review packet")
    if row.accepted and (provided != needed or any(d.decision == "revise" for d in row.decisions)):
        raise ValueError(
            f"Resolve each flagged check before acceptance. Pending: {sorted(needed - provided)[:12]}"
        )
