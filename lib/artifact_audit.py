"""Read-only consistency check for a portable artifacts directory or ZIP. No extraction."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def _digest(data):
    return sha256(
        json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    ).hexdigest()


def check(files, read):
    def load(name):
        return json.loads(read(name))

    problems = []
    absent = set()
    active = []
    if "film.json" in files:
        for scene in load("film.json")["scenes"]:
            key = scene["id"]
            root = f"scenes/{key}/"
            for name in ("design.json", "render.json", "review.json"):
                if root + name not in files:
                    absent.add(root + name)
            if root + "render.json" not in files:
                continue
            record = load(root + "render.json")
            for name, expected in {"design.json": record["design"], **record["files"]}.items():
                path = root + name
                if path not in files:
                    absent.add(path)
                elif sha256(read(path)).hexdigest() != expected:
                    problems.append(f"{key}: changed {name}")
            if root + "review.json" in files:
                review = load(root + "review.json")
                if review["id"] != key or review["revision"] != _digest(["scene_render", record]):
                    problems.append(f"{key}: stale review")
                elif review["accepted"] is not True:
                    problems.append(f"{key}: repair required")
                else:
                    active.append([key, review["revision"]])
    elif "workflow.json" in files:
        workflow = load("workflow.json")
        prior = None
        if "director.json" in files:
            director = load("director.json")
            if director["plan"] != workflow["plan"] or director["steps"] != workflow["order"]:
                problems.append("director and workflow disagree")
            prior = _digest(director)
        else:
            absent.add("director.json")
        expected_next = (workflow["order"] + ["render"])[len(workflow["active"])]
        if expected_next != workflow["next"]:
            problems.append("unexpected next phase")
        for i, row in enumerate(workflow["active"]):
            entry = dict(row)
            recorded = entry.pop("digest")
            actual = _digest(entry)
            phase = entry["phase"]
            if (
                actual != recorded
                or phase != workflow["order"][i]
                or (prior is not None and entry["parent"] != prior)
            ):
                problems.append(f"{phase}: invalid dependency chain")
            prior = actual
            active.append([phase, entry.get("submitted_utc")])
            receipt = f"history/{entry['revision']}/receipt.json"
            if "generated" in entry:
                if receipt not in files:
                    absent.add(receipt)
                elif load(receipt) != entry:
                    problems.append(f"{phase}: receipt differs from active record")
            for path, expected in entry["files"].items():
                if not path.startswith("artifacts/"):
                    continue
                name = path.removeprefix("artifacts/")
                if name not in files:
                    absent.add(name)
                elif sha256(read(name)).hexdigest() != expected:
                    problems.append(f"{phase}: changed {name}")
    else:
        absent.add("workflow.json")
    if "visual/sources.json" in files:
        source = load("visual/sources.json")["entry"].removeprefix("artifacts/")
        if source not in files:
            absent.add(source)
        elif source.startswith("visual/entry-"):
            entry = load(source)
            if entry.get("runtime") in {"pixijs"}:
                timeline = entry["timeline"].removeprefix("artifacts/")
                if timeline not in files:
                    absent.add(timeline)
                elif sha256(read(timeline)).hexdigest() != entry["sha256"]:
                    problems.append("bound timeline changed")
    mismatch = {}
    if "visual/timeline.json" in files:
        bundle = load("visual/timeline.json")
        if "scene_plan.json" in files:
            planned = {scene["id"] for scene in load("scene_plan.json")["scenes"]}
            if set(bundle) != planned:
                problems.append("timeline and scene plan have different scene IDs")
        for scene, version in bundle.items():
            name = f"scenes/{scene}.json"
            if name not in files:
                absent.add(name)
                continue
            current = load(name)
            if current != version:
                mismatch[scene] = sorted(
                    k
                    for k in current.keys() | version.keys()
                    if current.get(k) != version.get(k) or k not in current or k not in version
                )
    if "visual/keyframes.json" in files:
        for paths in load("visual/keyframes.json").values():
            for path in paths:
                name = path.removeprefix("artifacts/")
                if name not in files:
                    absent.add(name)
    return {
        "consistency": "conflict" if problems or mismatch else "incomplete" if absent else "consistent",
        "active": active,
        "timeline_scene_differences": mismatch,
        "problems": problems,
        "missing_count": len(absent),
        "missing_pixijs_files": sum(name.startswith("pixijs/") for name in absent),
        "missing_examples": sorted(absent)[:8],
    }


def audit(source):
    source = Path(source)
    if source.is_dir():
        files = {
            p.relative_to(source).as_posix(): p
            for p in source.rglob("*")
            if p.is_file() and p.resolve().is_relative_to(source.resolve())
        }
        return check(files, lambda name: files[name].read_bytes())
    with ZipFile(source) as z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        roots = [
            n[:-len(marker)] for n in names for marker in ("film.json", "scene_plan.json")
            if n == marker or n.endswith("/artifacts/" + marker) or n == "artifacts/" + marker
        ]
        if len(roots) != 1 or len(set(names)) != len(names):
            raise ValueError("Use one artifacts root with unique names")
        files = {n[len(roots[0]) :]: n for n in names if n.startswith(roots[0])}

        def read(name):
            item = z.getinfo(files[name])
            if item.file_size > 128 * 1024**2:
                raise ValueError("Large file. Audit the local artifacts directory instead.")
            return z.read(item)

        return check(files, read)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    try:
        result = audit(parser.parse_args().source)
    except (OSError, ValueError, IndexError, BadZipFile, KeyError, AttributeError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    raise SystemExit({"consistent": 0, "conflict": 1, "incomplete": 2}[result["consistency"]])
