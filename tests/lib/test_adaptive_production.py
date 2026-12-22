"""Exercise the production API with real local files and synthetic host responses."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml

from backlot.state import load_board_state
from lib.checkpoint import CheckpointValidationError as Invalid
from lib.checkpoint import get_completed_stages, init_project, write_checkpoint
from lib.execution_limits import ProductionPaused, authorize_extension, reserve, settle, status
from lib.export_probe import probe_output
from lib.independent_review import StageReview
from lib.material_inventory import annotate, excerpt, index_materials, validate_findings
from lib.production import next_action
from lib.production_plan import Plan, catalog, load_plan
from lib.production_policy import PolicyDenied, project_scope
from tests.contracts.test_phase0_contracts import sample_artifact
from tests.lib.test_independent_review import TESTS, agent, capabilities, result, save
from tools.base_tool import BaseTool, ToolResult

ROOT = Path(__file__).resolve().parents[2]


def example(name="auto"):
    return yaml.safe_load((ROOT / "examples/production" / f"{name}.yaml").read_text(encoding="utf-8"))


def create(tmp_path, data):
    return init_project("film", title="Film", production_plan=data, pipeline_dir=tmp_path)


def test_skill_catalog():
    from tools.tool_registry import registry
    registry.ensure_discovered()
    for entry in catalog().values():
        assert (ROOT / "skills" / (entry["skill"] + ".md")).is_file()
        for name in entry.get("tools", []):
            assert name in {"web_search", "web_fetch"} or registry.get(name), name


@pytest.mark.parametrize("level,reviews,blind", [
    ("standard", ["local"] * 3, False),
    ("pro", ["full"] * 3, True),
])
def test_compiler(level, reviews, blind):
    steps = Plan.model_validate({**example(), "level": level}).manifest()["stages"]
    assert [step["review"] for step in steps] == reviews
    assert steps[-1]["blind"] is blind


@pytest.mark.parametrize("change", [
    {"mode": "direct"}, {"level": "pro", "blind_review": False},
    {"level": "pro", "final_review": False}, {"level": "lite"}, {"steps": []},
    {"method": "code_only", "permissions": {"allow_video_generation": True}},
    {"permissions": {"allow_web_search": True}}, {"limits": {"max_cost_usd": -1}},
    {"research": "deep_research"}, {"research": "local_only", "permissions": {"allow_network": True}},
    {"permissions": {"allow_code_animation": False}}, {"permissions": {"allow_images": True}},
])
def test_reject_conflicting_requests(change):
    with pytest.raises(ValueError):
        Plan.model_validate({**example(), **change})


def test_local_steps_approval_and_frozen_plan(tmp_path):
    data = example()
    project = create(tmp_path, data)
    assert next_action(project)["stage"] == "balances"
    with pytest.raises(Invalid):
        write_checkpoint(tmp_path, "film", "visual_test", "in_progress", {})
    with pytest.raises(Invalid):
        write_checkpoint(tmp_path, "film", "balances", "completed", {})
    write_checkpoint(tmp_path, "film", "balances", "completed", {"monthly_totals": [40, 50]})
    art = {"frame_design": {"comparison": "120"}}
    with pytest.raises(Invalid, match="human gate"):
        write_checkpoint(tmp_path, "film", "visual_test", "completed", art, human_approved=True)
    write_checkpoint(tmp_path, "film", "visual_test", "awaiting_human", art)
    assert next_action(project)["action"] == "wait_for_user"
    with pytest.raises(Invalid):
        write_checkpoint(tmp_path, "film", "visual_test", "completed", art)
    with pytest.raises(Invalid):
        write_checkpoint(tmp_path, "film", "visual_test", "completed", {"frame_design": "new"}, human_approved=True)
    write_checkpoint(tmp_path, "film", "visual_test", "completed", art, human_approved=True)
    assert next_action(project)["stage"] == "compose"
    assert get_completed_stages(tmp_path, "film") == ["balances", "visual_test"]
    data["intent"] = "Another film"
    with pytest.raises(Invalid):
        create(tmp_path, data)
    (project / "production_plan.json").write_text(json.dumps(data))
    with pytest.raises(Invalid):
        next_action(project)
    assert load_board_state(project)["production_plan"]["invalid"]


def test_material_index(tmp_path, monkeypatch):
    from docx import Document
    from openpyxl import Workbook
    from PIL import Image
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    folder = tmp_path / "sources"
    folder.mkdir()
    doc = Document()
    doc.add_paragraph("private-button-phrase")
    doc.save(folder / "a.docx")
    book = Workbook()
    book.active["A1"] = 42
    book.save(folder / "b.xlsx")
    image = folder / "c.png"
    Image.new("RGB", (300, 300), "red").save(image)
    text = folder / "d.md"
    text.write_text("Step one\nbutton")
    pdf = PdfWriter()
    page = pdf.add_blank_page(200, 200)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 10 100 Td (Manual) Tj ET")
    page[NameObject("/Contents")] = stream
    pdf.write(folder / "e.pdf")
    project = create(tmp_path, {**example("local"), "materials": [str(folder)]})
    rows = index_materials(project)
    assert len(rows) == 5
    a, b, c, d, e = (row["id"] for row in rows)
    assert excerpt(project, a, query="button")["parts"][0]["locator"] == "paragraph 1"
    assert excerpt(project, b)["parts"][0]["text"] == "42"
    assert excerpt(project, e)["parts"][0]["text"] == "Manual"
    annotate(project, c, "verified red")
    assert excerpt(project, c)["notes"] == "verified red"
    monkeypatch.setattr("lib.material_inventory._extract", lambda *_: pytest.fail("re-extracted"))
    assert rows == index_materials(project)
    monkeypatch.undo()
    board = load_board_state(project)
    assert "private-button-phrase" not in json.dumps(board)
    assert board["production_plan"]["materials"] == 5
    row = {"claim": "button", "source": d, "locator": "line 2"}
    validate_findings(project, {"findings": [row]})
    for change in [{"source": "https://example.org"}, {"locator": "line 3"}]:
        with pytest.raises(Invalid):
            validate_findings(project, {"findings": [{**row, **change}]})
    text.write_text("Different")
    with pytest.raises(Invalid):
        excerpt(project, d)
    assert index_materials(project)[3]["id"] != d


def test_critical_research_and_selective_sendback(tmp_path):
    source = tmp_path / "facts.txt"
    source.write_text("73% of users prefer X")
    plan = example("local")
    plan["version"] = "1.0"  # Frozen legacy projects retain automatic independent retries.
    plan["materials"] = [str(source)]
    plan["steps"][1:1] = [
        {"name": "logo", "goal": "Plan wordmark", "outputs": ["mark"], "skills": ["code"]},
        {"name": "label", "goal": "Show percentage", "outputs": ["card"],
         "inputs": ["evidence_notes"], "skills": ["data"]},
        {"name": "check", "critical": True, "inputs": ["card"], "outputs": ["proof"],
         "goal": "Verify figure", "skills": ["data"]},
    ]
    project = create(tmp_path, plan)
    identity = index_materials(project)[0]["id"]
    for n in range(2):
        run = StageReview(project, "research")
        run.freeze(run.criteria_packet(), TESTS, host=capabilities(), coordinator="producer",
                   designer=agent(f"criteria-{n}"))
        work = {"evidence_notes": {"findings": [
            {"claim": "73% of users prefer X", "source": identity, "locator": "line 1"}]}}
        run.submit(agent(f"author-{n}"), work)
        assert run.review_packet()["evidence_sources"] == {identity: str(source)}
        verdict = run.record(agent(f"reviewer-{n}"), result(run))
        save(run, work, verdict)
        if n:
            break
        write_checkpoint(tmp_path, "film", "logo", "completed", {"mark": "bold"})
        write_checkpoint(tmp_path, "film", "label", "completed", {"card": "73%"})
        proof = StageReview(project, "check")
        assert proof.criteria_packet()["inputs"] == {"card": "73%"}
        proof.freeze(proof.criteria_packet(), TESTS, host=capabilities(), coordinator="producer",
                     designer=agent("check-design"))
        work = {"proof": "73"}
        proof.submit(agent("check-author"), work)
        save(proof, work, proof.record(agent("check-critic"), result(proof, "research")), "failed")
        assert next_action(project)["stage"] == "research"
    assert next_action(project)["stage"] == "label"
    assert get_completed_stages(tmp_path, "film") == ["research", "logo"]


def test_budget_and_nested_tools(tmp_path):
    class Probe(BaseTool):
        name = "audio_probe"
        capability = "analysis"

        def execute(self, inputs):
            if inputs.get("nested"):
                return Generate().execute({})
            return ToolResult(success=True)

    class Generate(Probe):
        name = "seedance_video"
        capability = "video_generation"

    project = create(tmp_path, {**example("direct"), "limits": {"max_calls": 2}})
    with pytest.raises(PolicyDenied):
        Probe().execute({"project_dir": str(project)})
    write_checkpoint(tmp_path, "film", "compose", "in_progress", {})
    with project_scope(project):
        with pytest.raises(PolicyDenied, match="seedance"):
            Probe().execute({"nested": True})
        assert Probe().execute({}).success
        with pytest.raises(ProductionPaused):
            Probe().execute({})
    assert status(project, "compose")["calls"] == 2
    authorize_extension(project, "compose", calls=1, user_decision="Allow one extra probe")
    with pytest.raises(ProductionPaused):
        reserve(project, "compose", cost=0.01)
    assert Probe().execute({"project_dir": str(project)}).success


def test_durable_stops(tmp_path):
    project = create(tmp_path, {**example(), "limits": {"max_revisions": 1, "max_tokens": 12}})
    key = reserve(project, "balances", tokens=10)
    settle(project, key, tokens=8)
    with pytest.raises(ValueError):
        settle(project, key, tokens=1)
    with pytest.raises(ProductionPaused):
        reserve(project, "balances", tokens=5)
    for _ in range(2):
        write_checkpoint(tmp_path, "film", "balances", "in_progress", {})
        write_checkpoint(tmp_path, "film", "balances", "failed", {}, error="missing value")
    assert next_action(project)["action"] == "paused"
    assert load_board_state(project)["execution"]["paused"]
    with pytest.raises(ProductionPaused):
        write_checkpoint(tmp_path, "film", "balances", "in_progress", {})
    authorize_extension(project, "balances", user_decision="One more correction", revisions=1)
    assert next_action(project)["action"] == "revise"


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Requires FFmpeg")
@pytest.mark.parametrize("authored", [False, True])
@pytest.mark.parametrize("level,options", [
    ("standard", {"final_review": True}),
    ("standard", {"blind_review": True, "final_review": True}),
    ("standard", {"blind_review": True}),
    ("pro", {}),
])
def test_dispatch_and_actual_export(tmp_path, level, options, authored):
    data = {**example("direct"), **options, "level": level, "duration_seconds": 1,
            "resolution": "160x90", "require_audio": False}
    if authored:
        data.update(mode="auto", method="code_only",
                    steps=[dict(name="compose", goal="Show the pattern", skills=["code", "compose"])])
    project = create(tmp_path, data)
    plan = load_plan(project)
    run = StageReview(project, "compose")
    full = level == "pro"
    final = full or options.get("final_review", False)
    assert run.blind is (full or options.get("blind_review", False))
    assert run.viewer_only is (not final)
    assert next_action(project)["final_review"] is final
    run.freeze(run.criteria_packet(), TESTS, host=capabilities(), coordinator="producer",
               designer=agent("designer") if full else None)
    video = project / "renders/output.mp4"
    video.write_bytes(b"bad")
    work = {key: sample_artifact(key) for key in ("render_report", "final_review")}
    checks = work["final_review"]["checks"]
    strength = checks.pop("creative_strength")
    strength.update(core_strength=plan.core_strength, success_test=plan.success_test)
    strength["evidence"][0]["at_seconds"] = .4
    checks["technical_probe"]["duration_seconds"] = 1
    if not final:
        del work["final_review"]
    director = agent("director") if full else None
    with pytest.raises(Invalid, match="ffprobe"):
        run.submit(director, work)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10",
                    "-t", "1", str(video)], check=True)
    report = probe_output(video)
    output = work["render_report"]["outputs"][0]
    output.update(resolution=report["resolution"], duration_seconds=report["duration_seconds"])
    artwork = None
    if authored:
        from lib.artwork import make_study
        with pytest.raises(Invalid, match="artwork"):
            run.submit(director, work)
        board = example("staging")
        board.update(canvas=[160, 90], objects={
            "bars": dict(job="Signal", design="Test pattern", support="Raster", z=1, box=[0, 0, 160, 90])
        }, beats=[dict(at=t, focus="bars", action="Sweep", cue="Edge", state="Moving") for t in (.1, .4, .6)])
        receipt = make_study(project, board, output["path"])
        artwork = {output["path"]: dict(proof=receipt["proof"], weakest=1, decision="Keep contrast",
                                      observations=["First stripe", "Center overlap", "Last stripe"])}
    run.submit(director, work, artwork=artwork)
    if run.blind:
        assert set(run.blind_packet()) == {"audience", "media"}
        with pytest.raises(Invalid, match="blind.json" if final else "not scheduled"):
            run.review_packet()
        with pytest.raises(Invalid):
            save(run, work, None)
        observations = {"clip-01.mp4": {"takeaway": "Two colors", "observation": "Bars", "at_seconds": .4}}
        receipt = run.record_blind(agent("viewer"), observations)
        if not final:
            assert receipt == StageReview(project, "compose").blind_receipt()
            with pytest.raises(Invalid, match="not scheduled"):
                run.review_packet()
            with pytest.raises(ProductionPaused, match="does not dispatch"):
                reserve(project, "compose", label="om-reviewer")
            with pytest.raises(Invalid, match="receipt"):
                save(run, work, {**receipt, "observations": {}})
            save(run, work, receipt)
            assert next_action(project)["action"] == "finished"
            assert not (run.attempt / "verdict.json").exists()
            video.write_bytes(b"changed")
            assert next_action(project)["stage"] == "compose"
            return
        with pytest.raises(Invalid):
            run.blind_receipt()
        with pytest.raises(Invalid):
            save(run, work, None)
    else:
        assert not (run.attempt / "media").exists()
        with pytest.raises(ProductionPaused, match="does not dispatch"):
            reserve(project, "compose", label="om-viewer")
        with pytest.raises(Invalid):
            run.blind_packet()
    packet = run.review_packet()
    reply = {"packet_id": packet["packet_id"], "decision": "pass", "counterevidence": "Checked end",
             "checks": {k: {"result": "pass", "evidence": "Observed at .4s"} for k in ("pulse", "manifest")},
             "creative_strength": strength}
    if run.blind:
        reply["comparison"] = {"clip-01.mp4": "Observed expected bars"}
    with pytest.raises(Invalid):
        run.record(agent("producer"), reply)
    if authored:
        assert packet["frame_studies"][output["path"]].endswith("sheet.png")
        assert packet["study_times"][output["path"]] == [.1, .4, .6]
        assert "Keep contrast" not in json.dumps(packet)
        assert set(packet["visual_tests"]) == {"visual_art", "visual_camera", "visual_graphics"}
        with pytest.raises(Invalid, match="cover the manifest"):
            run.record(agent("critic"), reply)
        for k in packet["visual_tests"]:
            reply["checks"][k] = {"result": "pass", "evidence": "Read the bars",
                                  "samples": [{"output_path": output["path"], "at_seconds": t,
                                               "observation": "Bars change at this time"} for t in (.1, .6)]}
        second = reply["checks"]["visual_camera"]["samples"][1]
        for bad in (.1, 1, -1, False, float("nan")):
            second["at_seconds"] = bad
            with pytest.raises(Invalid, match="visual_camera"):
                run.record(agent("critic"), reply)
        second["at_seconds"] = .6
        samples = reply["checks"]["visual_graphics"]["samples"]
        reply["checks"]["visual_graphics"]["samples"] = [dict(samples[0], at_seconds=.3)]
        with pytest.raises(Invalid, match="visual_graphics"):
            run.record(agent("critic"), reply)
        reply["checks"]["visual_graphics"]["samples"] = samples
    else:
        assert "visual_tests" not in packet
    # Even a valid report and a claimed creative pass cannot substitute for a sealed review.
    checks["creative_strength"] = strength
    with pytest.raises(Invalid, match="sealed reviewer verdict required"):
        save(run, work, None)
    verdict = run.record(agent("critic"), reply)
    save(run, work, verdict)
    assert next_action(project)["action"] == "finished"
    video.write_bytes(b"changed")
    assert next_action(project)["stage"] == "compose"


def test_same_issue_pauses_until_bounded_arbitration(tmp_path):
    data = {**example(), "version": "1.0"}
    data["steps"][0]["critical"] = True
    project = create(tmp_path, data)
    for n in range(2):
        run = StageReview(project, "balances")
        run.freeze(run.criteria_packet(), TESTS, host=capabilities(), coordinator="producer",
                   designer=agent(f"criteria-{n}"))
        work = {"monthly_totals": [40]}
        run.submit(agent(f"author-{n}"), work)
        verdict = run.record(agent(f"critic-{n}"), result(run, "balances"))
        save(run, work, verdict, "failed")
    assert "requires arbitration" in next_action(project)["reason"]
    reserve(project, "balances", label="om-arbiter")
    run.arbitrate(agent("arbiter"), action="escalate", reason="Conflicting goals", evidence="Deadline")
    assert "escalated" in next_action(project)["reason"]
    authorize_extension(project, "balances", revisions=1, user_decision="Correct the input once")
    assert next_action(project)["action"] == "revise"
    with pytest.raises(ProductionPaused):
        run.arbitrate(agent("arbiter2"), action="revise", reason="Again", evidence="Deadline")


def test_plan_rejects_ambiguous_dependencies():
    for change in ({"inputs": ["missing"]}, {"skills": ["unknown"]}, {"outputs": ["frame_design"]}):
        data = example()
        data["steps"][0].update(change)
        with pytest.raises(ValueError):
            Plan.model_validate(data)


def test_disabled_provider_is_removed_before_ranking(tmp_path):
    from lib.production_policy import permitted_providers
    from tools.tool_registry import registry
    registry.ensure_discovered()
    project = create(tmp_path, example())
    with project_scope(project):
        candidates = [registry.get(name) for name in ("seedance_video", "image_selector", "video_trimmer")]
        assert [tool.name for tool in permitted_providers(candidates)] == ["video_trimmer"]


def test_last_budgeted_call_can_be_saved(tmp_path):
    project = create(tmp_path, {**example(), "limits": {"max_calls": 1}})
    write_checkpoint(tmp_path, "film", "balances", "in_progress", {})
    reserve(project, "balances")
    assert next_action(project)["action"] == "resume"
    write_checkpoint(tmp_path, "film", "balances", "completed", {"monthly_totals": [40]})
    assert next_action(project)["action"] == "paused"
    assert get_completed_stages(tmp_path, "film") == ["balances"]


@pytest.mark.parametrize("tool,reason", [
    ("seedance_video", PolicyDenied), ("unknown_tool", ValueError), ("minimax_image", PolicyDenied),
    ("tts_selector", PolicyDenied), ("hyperframes_compose", PolicyDenied),
])
def test_preflight_rejects_unavailable_scope_before_freeze(tmp_path, tool, reason):
    plan = example()
    plan["steps"][0]["tools"] = [tool]
    with pytest.raises(reason):
        create(tmp_path, plan)
    assert not (tmp_path / "film/production_plan.json").exists()


def test_refresh_reopens_research_without_losing_prior_results(tmp_path):
    source = tmp_path / "note.md"
    source.write_text("one")
    data = example("local")
    data["steps"][0]["critical"] = False
    data["materials"] = [str(source)]
    project = create(tmp_path, data)
    identity = index_materials(project)[0]["id"]
    work = {"evidence_notes": {"findings": [{"source": identity, "claim": "one", "locator": "line 1"}]}}
    write_checkpoint(tmp_path, "film", "research", "completed", work)
    assert next_action(project)["stage"] == "compose"
    source.write_text("two")
    index_materials(project)
    assert next_action(project)["stage"] == "research"
    assert list((project / "history").glob("checkpoint_research_*.json"))


def test_direction_handoff_and_legacy_plans(tmp_path):
    from lib.visual_review import visual_tests, supported
    data = example("direct")
    data["final_review"] = True
    data["visual_direction"] = example()["visual_direction"]
    project = create(tmp_path, data)
    run = StageReview(project, "compose")
    packet = run.criteria_packet()
    assert next_action(project)["visual_tests"] == packet["visual_tests"]
    assert packet["visual_tests"]["visual_art"]["test"] == data["visual_direction"]["art"]
    with pytest.raises(Invalid, match="cannot replace"):
        run.freeze(packet, {"visual_art": TESTS["pulse"]}, host=capabilities(), coordinator="producer")
    legacy = {**example(), "version": "1.0"}
    del legacy["visual_direction"]
    assert not visual_tests(Plan.model_validate(legacy))
    outputs = {k: {"path": k, "duration": 1} for k in ("A", "B")}
    samples = [dict(output_path="A", at_seconds=.3, observation="contrast")]
    assert not supported("visual_graphics", samples, outputs)
    assert not supported("visual_graphics", samples + [dict(samples[0], output_path="C")], outputs)
    assert supported("visual_graphics", samples + [dict(samples[0], output_path="B")], outputs)


@pytest.mark.parametrize("mode", ["auto", "direct"])
def test_default_delivery_never_dispatches_review(tmp_path, mode):
    data = dict(example("direct"), mode=mode)
    del data["level"]
    assert Plan.model_json_schema()["properties"]["level"]["enum"] == ["standard", "pro"]
    data["steps"][0]["critical"] = True
    project = create(tmp_path, data)
    action = next_action(project)
    assert action["level"] == "standard" and action["final_review"] is False
    assert action["review"] == "local" and not action["blind"]
    assert action["review_policy"] == "local_delivery"
    assert status(project, "compose")["calls"] == 0
    assert action["outputs"] == action["skill_contracts"]["compose"]["fields"] == ["render_report"]
    assert "visual_tests" not in action
    run = StageReview(project, "compose")
    with pytest.raises(Invalid, match="Local"):
        run.criteria_packet()
    with pytest.raises(Invalid, match="not scheduled"):
        run.blind_packet()
    for role in ["om-criteria", "om-viewer", "openmontage:om-reviewer", "om-arbiter"]:
        with pytest.raises(ProductionPaused, match="does not dispatch"):
            reserve(project, "compose", label=role)
    assert status(project, "compose")["calls"] == 0
    with pytest.raises(Invalid, match="verdicts"):
        write_checkpoint(tmp_path, "film", "compose", "completed", {}, review={"decision": "pass"})
    assert not (project / "reviews").exists()


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="Requires FFmpeg")
@pytest.mark.parametrize("authored", [False, True])
def test_standard_local_export_and_recovery(tmp_path, monkeypatch, authored):
    from lib.artwork import make_study
    from lib.production import run
    from types import SimpleNamespace

    data = dict(example("direct"), mode="auto" if authored else "direct", duration_seconds=1, resolution="160x90",
                require_audio=False, visual_direction=example()["visual_direction"])
    if authored:
        data.update(method="code_only", steps=[dict(name="compose", goal="Animate bars",
                                                   skills=["code", "compose"], gate=True)])
    project = create(tmp_path, data)
    monkeypatch.setattr("lib.production.PROJECTS_DIR", tmp_path)
    info = run(SimpleNamespace(command="start", project="film"))
    assert info["visual_direction"] == data["visual_direction"]
    assert "visual_tests" not in info
    video = project / "renders/output.mp4"
    video.write_bytes(b"bad")
    report = {"version": "1.0", "outputs": [dict(path="renders/output.mp4", format="mp4",
                                                 duration_seconds=1, resolution="160x90")]}
    doc = dict(stage="compose", status="awaiting_human" if authored else "completed",
               artifacts={"render_report": report})

    def submit():
        path = tmp_path / "save.json"
        path.write_text(json.dumps(doc))
        return run(SimpleNamespace(command="save", project="film", path=path))

    with pytest.raises(Invalid, match="ffprobe"):
        submit()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=10",
                    "-t", "1", str(video)], check=True)
    report["outputs"][0]["duration_seconds"] = 2
    with pytest.raises(Invalid, match="differs"):
        submit()
    report["outputs"][0]["duration_seconds"] = 1
    if authored:
        with pytest.raises(Invalid, match="artwork"):
            submit()
        board = example("staging")
        board.update(canvas=[160, 90], objects={
            "bars": dict(job="Signal", design="Pattern", support="Raster", z=1, box=[0, 0, 160, 90])
        }, beats=[dict(at=t, focus="bars", action="Sweep", cue="Edge", state="Moving") for t in (.1, .4, .6)])
        path = report["outputs"][0]["path"]
        proof = make_study(project, board, path)
        report["metadata"] = {"artwork": {path: dict(proof=proof["proof"], weakest=1, decision="Keep",
                                                      observations=["Edge", "Motion", "Overlap"])}}
        assert submit()["action"] == "wait_for_user"
        doc.update(status="completed", human_approved=True)
    assert submit() == {"action": "finished"}
    assert not (project / "reviews").exists()
    monkeypatch.setattr("lib.export_probe.probe_output", lambda *_: pytest.fail("repeated ffprobe"))
    assert next_action(project) == {"action": "finished"}
    if authored:
        Path(proof["frames"][1]).write_bytes(b"modified")
    else:
        video.write_bytes(b"modified")
    assert next_action(project)["stage"] == "compose"


@pytest.mark.parametrize("mode", ["auto", "direct"])
@pytest.mark.parametrize("options,policy,blind,final", [
    ({}, "local", False, False),
    ({"blind_review": False, "final_review": False}, "local", False, False),
    ({"blind_review": True}, "blind", True, False),
    ({"final_review": True}, "final", False, True),
    ({"blind_review": True, "final_review": True}, "final", True, True),
    ({"level": "pro"}, "full", True, True),
])
def test_review_switches_and_board(tmp_path, mode, options, policy, blind, final):
    data = dict(example("direct"), mode=mode, **options)
    project = create(tmp_path, data)
    assert create(tmp_path, data) == project
    plan = load_plan(project)
    info = next_action(project)
    board = load_board_state(project)["production_plan"]
    assert info["level"] == board["level"] == plan.level
    assert info["review"] == policy
    assert board["blind_review"] is info["blind"] is blind
    assert board["final_review"] is info["final_review"] is final
    assert info["outputs"] == (["render_report", "final_review"] if final else ["render_report"])
    for role, enabled in [("om-viewer", blind), ("om-reviewer", final)]:
        if enabled:
            key = reserve(project, "compose", label=role)
            settle(project, key, tokens=1)
            with pytest.raises(ProductionPaused, match="already dispatched"):
                reserve(project, "compose", label="openmontage:" + role)
        else:
            with pytest.raises(ProductionPaused, match="does not dispatch"):
                reserve(project, "compose", label=role)


@pytest.mark.parametrize("mode", ["auto", "direct"])
@pytest.mark.parametrize("option", ["blind_review", "final_review"])
def test_no_pro_downgrade(tmp_path, mode, option):
    data = dict(example("direct"), mode=mode, level="pro", **{option: False})
    with pytest.raises(ValueError, match="Pro requires both"):
        create(tmp_path, data)
    assert not (tmp_path / "film/production_plan.json").exists()


@pytest.mark.parametrize("version,level,policy,blind", [
    ("1.0", "lite", "final", False),
    ("1.1", "lite", "final", False),
    ("1.1", "standard", "final", True),
    ("1.1", "pro", "full", True),
    ("1.2", "pro", "local", False),
])
def test_pre_switch_frozen_plan_is_read_only(tmp_path, version, level, policy, blind):
    from lib.production_plan import digest
    project = create(tmp_path, dict(example("direct"), mode="auto"))
    path = project / "production_plan.json"
    data = json.loads(path.read_text())
    del data["final_review"]
    data.update(version=version, level=level, blind_review=False if version == "1.2" else None)
    if policy != "local":
        data["steps"][0]["outputs"].append("final_review")
    path.write_text(json.dumps(data))
    marker_path = project / "project.json"
    marker = json.loads(marker_path.read_text())
    marker.update(plan_id=digest(data), creative_review_required=policy != "local")
    marker_path.write_text(json.dumps(marker))
    action = next_action(project)
    assert action["blind"] is blind and action["review"] == policy
    assert json.loads(path.read_text()) == data
    if level == "lite":
        with pytest.raises(ValueError):
            Plan.model_validate(data)
