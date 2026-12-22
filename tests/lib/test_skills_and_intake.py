from pathlib import Path

import pytest
import yaml

from lib.intake import Intake
from lib.production_plan import Plan, catalog
from lib.production_policy import preflight_plan
from lib.skill_audit import audit, check_guidance, report

ROOT = Path(__file__).resolve().parents[2]


def example(name="auto"):
    return yaml.safe_load((ROOT / f"examples/production/{name}.yaml").read_text(encoding="utf-8"))


def test_inventory_is_complete_and_current():
    rows, stages = audit()
    assert len(rows) >= 169 and stages >= 88
    assert (ROOT / "docs/SKILL_COVERAGE.md").read_text(encoding="utf-8") == report()
    assert rows["pipelines/hybrid/idea-director"][0] == "pipeline"
    assert len(catalog()) >= 55


@pytest.mark.parametrize("mode", ["auto", "direct"])
def test_every_reusable_skill_compiles_and_names_eligible_tools(mode):
    data = example(mode)
    data.update(method="hybrid", runtime=None, research="gap_fill", permissions={
        key: True for key in ("allow_network", "allow_web_search", "allow_stock_media",
                              "allow_video_generation", "allow_image_generation", "allow_audio_generation")})
    for key, entry in catalog().items():
        data["steps"][0].update(skills=[key], tools=entry.get("tools", []))
        data["final_review"] = mode == "direct" and key == "review"
        plan = Plan.model_validate(data)
        preflight_plan(plan)
        assert plan.manifest()["stages"][0]["skill_contracts"][key]["verify"] == entry["verify"]
        assert not any(path.startswith("pipelines/") for step in plan.manifest()["stages"]
                       for path in step["skills"])
    for path, (scope, _) in audit()[0].items():
        if scope == "pipeline":
            for name in (path, path.split("/")[-1], path.replace("/", "-")):
                data["steps"][0]["skills"] = [name]
                with pytest.raises(ValueError):
                    Plan.model_validate(data)


@pytest.mark.parametrize("directive", [
    "After sample approval, the agent MUST enter the pipeline.",
    "Use either the `animation` or `cinematic` pipeline.",
    "Read skills/pipelines/animation/asset-director.md",
    "Re-run the proposal stage before rendering.",
    "Render auto-routes to Remotion by default.",
    "At preflight the proposal stage\nMUST choose a provider.",
])
def test_shared_guidance_rejects_workflow_redirects(directive):
    with pytest.raises(ValueError, match="Fixed workflow instruction"):
        check_guidance("tool or technique", directive)
    check_guidance("quality", "Do not start a pipeline. Check the approved motion and camera direction.")


@pytest.mark.parametrize("key", ["seedance_prompt", "image_provider", "lip_sync", "music"])
def test_provider_specific_skills_do_not_enable_generation(key):
    data = example()
    data["steps"][0]["skills"] = [key]
    with pytest.raises(ValueError, match="disabled"):
        Plan.model_validate(data)


@pytest.mark.parametrize("tool", ["ask_user", "AskUserQuestion", "request_user_input_async", "request_user_input", None])
def test_intake_host_adapters(tool):
    brief = Intake(request="做一个视频", available_tools=[tool] if tool else [],
                   known={"audience": "刚入学的孩子"}, ask=["audience", "intent", "intent", "method"])
    payload = brief.prepare()
    assert payload["pending"] == ["intent", "method"]
    assert payload["tool"] == tool
    if tool == "ask_user":
        args = payload["arguments"]
        assert args["mode"] == "questionnaire" and args["async"] is False
        assert [s["id"] for s in args["steps"]] == ["intent", "method"]
        assert all(2 <= len(s["options"]) <= 4 for s in args["steps"])
    elif tool:
        assert len(payload["arguments"]["questions"]) == 2
    else:
        assert len(payload["questions"]) == 2
    with pytest.raises(ValueError, match="Wait"):
        brief.apply(example())


def test_minimax_answers_are_bound_and_never_grant_spend():
    raw = example("intake")
    data = example()
    for field in ("intent", "audience", "request"):
        del data[field]
    raw["answers"] = {"intent": "看懂累积差异", "audience": "学生", "method": "code_only"}
    brief = Intake.model_validate(raw)
    assert brief.prepare()["action"] == "ready"
    plan = brief.apply(data)
    assert plan.intent == "看懂累积差异" and plan.audience == "学生"
    with pytest.raises(ValueError, match="method"):
        brief.apply({**data, "method": "generative"})
    with pytest.raises(ValueError, match="budget"):
        brief.apply({**data, "limits": {"max_cost_usd": 1}})


def test_skip_precise_edit_and_enforce_offline_answer():
    assert Intake(request="Cut to 6 seconds", precise_edit=True).prepare()["action"] == "ready"
    plan = example("local")
    brief = Intake(request=plan["request"], ask=["sources"], answers={"sources": "local_only"})
    with pytest.raises(ValueError):
        brief.apply({**plan, "permissions": {"allow_network": True}})
