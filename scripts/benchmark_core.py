"""Run from repo root with python scripts/benchmark_core.py. No network, projects or models needed."""
import json
from pathlib import Path
import statistics
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

sys.path.insert(0, str(Path.cwd()))


def measure(fn, count):
    fn()
    timings = []
    for _ in range(count):
        start = time.perf_counter()
        fn()
        timings.append(round(1000 * (time.perf_counter() - start), 3))
    return {"median_ms": statistics.median(timings), "samples_ms": timings}


def benchmark(root):
    from lib.checkpoint import init_project, write_checkpoint, validate_checkpoint
    from lib.production import next_action
    from lib.production_plan import load_plan
    from lib.units import skill_packet
    from schemas.artifacts import validate_artifact

    steps = [dict(name=f"part{i}", goal="Check numbered facts", skills=["script", "evidence_trace"],
                  inputs=[f"data{i-1}"] if i else [], outputs=[f"data{i}"]) for i in range(12)]
    steps.append(dict(name="compose", goal="Assemble", skills=["code", "compose"]))
    project = init_project("bench", title="bench", pipeline_dir=root, production_plan={
        "request": "Teach tides", "intent": "Explain tides", "audience": "students",
        "success_test": "Explain the difference", "core_strength": "Two clocks", "steps": steps})
    for i in range(12):
        write_checkpoint(root, "bench", f"part{i}", "completed", {f"data{i}": {"claim": i}})
    cp = json.loads((project / "checkpoint_part1.json").read_text())
    assert next_action(project)["stage"] == "compose"
    report = {"version": "1.0", "outputs": [
        {"path": "test.mp4", "format": "mp4", "resolution": "1920x1080", "duration_seconds": 10}]}
    plan = load_plan(project)
    result = {
        "status_12": measure(lambda: next_action(project), 11),
        "one_checkpoint": measure(lambda: validate_checkpoint(cp, project=project), 31),
        "render_contract": measure(lambda: validate_artifact("render_report", report), 31),
        "shot_packet": measure(lambda: skill_packet("shot_selection", {
            "slot": "start", "candidates": ["x"]}, "archive_match"), 31),
        "manifest": measure(plan.manifest, 31),
    }
    for name, args in [("catalog", ["catalog", "--skill", "shot_selection"]),
                       ("check", ["check", "examples/production/atomic-documentary.yaml"])]:
        def invoke():
            return subprocess.check_output([sys.executable, "-m", "lib.production", *args])
        result[name + "_fresh_process"] = measure(invoke, 5)
        result[name + "_bytes"] = len(invoke())
    content = json.dumps(next_action(project), ensure_ascii=False, indent=2).encode()
    result["status_bytes"] = len(content)
    result["fixture_bytes"] = sum(p.stat().st_size for p in project.rglob("*") if p.is_file())
    if sys.platform.startswith("linux"):
        import resource
        result["peak_rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(benchmark(Path(tmp)), indent=2))
