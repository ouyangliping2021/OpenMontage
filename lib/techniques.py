"""Independent Auto techniques keyed by stable IDs."""
from functools import lru_cache
import json

from lib.paths import REPO_ROOT


@lru_cache(maxsize=1)
def index():
    return json.loads((REPO_ROOT / "skills/techniques.json").read_text(encoding="utf-8"))


def resolve(skill, name):
    item = index().get(name)
    if not item or item["skill"] != skill:
        raise ValueError(f"Unknown technique {name!r} for {skill}")
    return {"name": name, **item}


def choices(spec):
    return dict(spec.get("techniques", {}))


def available(skill):
    return {name: entry["method"] for name, entry in index().items() if entry["skill"] == skill}
