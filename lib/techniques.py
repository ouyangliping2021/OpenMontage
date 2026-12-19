"""Index the independent technique tables, never the surrounding workflow instructions."""
from __future__ import annotations

from functools import lru_cache
import re

from lib.paths import REPO_ROOT

_ROW = re.compile(r"\| `([a-z][a-z0-9_]+)` \| `([a-z][a-z0-9_]+)` \| ([^|]+) \| ([^|]+) \|")


@lru_cache(maxsize=1)
def index():
    skills = REPO_ROOT / "skills"
    by_name, by_guide = {}, {}
    for file in sorted((skills / "pipelines").glob("*/*.md")):
        guide = file.relative_to(skills).with_suffix("").as_posix()
        choices = by_guide[guide] = {}
        with file.open(encoding="utf-8") as source:
            for line in source:
                if line.rstrip() == "## Independent techniques":
                    break
            else:
                raise ValueError(f"Missing independent techniques in {guide}")
            header = [next(source, "").strip() for _ in range(3)]
            if header != ["", "| Technique | Skill | Method | Reject when |", "| --- | --- | --- | --- |"]:
                raise ValueError(f"Invalid technique table in {guide}")
            for line in source:
                if not line.strip():
                    break
                match = _ROW.fullmatch(line.rstrip())
                if not match:
                    raise ValueError(f"Malformed technique in {guide}: {line}")
                name, skill, method, failure = match.groups()
                if name in by_name or skill in choices:
                    raise ValueError(f"Duplicate technique or skill in {guide}: {name}")
                choices[skill] = name
                by_name[name] = {"skill": skill, "method": method, "reject_when": failure}
        if not choices:
            raise ValueError(f"Empty technique table in {guide}")
    return by_name, by_guide


def resolve(skill, name):
    item = index()[0].get(name)
    if not item or item["skill"] != skill:
        raise ValueError(f"Unknown technique {name!r} for {skill}")
    return {"name": name, **item}


def choices(spec):
    # Fixed stages inherit only their own entries. Dynamic steps must opt in.
    if "techniques" in spec:
        return dict(spec["techniques"])
    return dict(index()[1].get(spec.get("skill"), {}))


def available(skill):
    return {name: entry["method"] for name, entry in index()[0].items() if entry["skill"] == skill}
