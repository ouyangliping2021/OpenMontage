"""Persistence and packet boundaries for host-native subagents.

The host dispatches tasks and attests to their IDs and context. This module
checks the handoffs and evidence, without calling a model or judging quality.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from copy import deepcopy
from pathlib import Path

from lib.file_digest import fingerprint
from lib.export_probe import export_path, export_records
from lib.visual_review import supported, visual_tests
from lib.checkpoint import CheckpointValidationError, _enforce_stage_prerequisites
from lib.pipeline_loader import get_stage_order
from lib.production_plan import DYNAMIC, PLAN, load_plan, manifest_for
from lib.execution_limits import check_start, check_arbitration


def _require(condition, message):
    if not condition:
        raise CheckpointValidationError(f"Independent review: {message}")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def validate_host(host: dict) -> dict:
    """Check the EP's host attestation before dispatch, irrespective of client brand."""
    _require(isinstance(host, dict) and set(host) == {"name", "dispatch", "fresh_context", "task_ids"},
             "supply a host capability report, not just a client name")
    _require(_text(host["name"]) and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", host["name"]),
             "host name must be a short client identifier")
    _require(host["dispatch"] in ("subagent", "isolated-session")
             and host["fresh_context"] is True and host["task_ids"] is True,
             "host must support fresh contexts and distinct task or session IDs")
    return dict(host)


def _digest(value):
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CheckpointValidationError(f"Missing or invalid independent review file: {path}") from exc


def _save(path, value):
    data = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)
    try:
        with path.open("x", encoding="utf-8") as out:
            out.write(data)
    except FileExistsError as exc:
        raise CheckpointValidationError(f"Review record already frozen: {path.name}") from exc


def _public(value):
    """Strip production-only annotations, including nested freeform metadata."""
    if isinstance(value, list):
        return [_public(x) for x in value]
    if isinstance(value, dict):
        hidden = {"metadata", "decision_log", "decision_log_ref", "self_review", "review",
                  "agent_response", "conversation", "history", "why_this_works", "verification_notes"}
        return {k: _public(v) for k, v in value.items() if k not in hidden}
    return value


def _content(artifacts):
    # Normalize only fields added by the checkpoint writer / human gate.
    data = deepcopy(artifacts)
    proposal = data.get("proposal_packet", {})
    proposal.get("production_plan", {}).pop("decision_log_ref", None)
    proposal.pop("approval", None)
    data.get("render_report", {}).pop("decision_log_ref", None)
    data.get("final_review", {}).get("checks", {}).pop("creative_strength", None)
    return data


class StageReview:
    """One coordinator per project. Reopen this object after any host turn."""

    def __init__(self, project: Path, stage: str):
        self.project = Path(project).resolve()
        self.marker = _read(self.project / "project.json")
        _require(self.marker.get("review_mode") == "multi-agent" and self.marker.get("project_id") == self.project.name,
                 "missing multi-agent project identity")
        self.pipeline = self.marker["pipeline_type"]
        manifest = manifest_for(self.project, self.pipeline)
        self.plan = load_plan(self.project) if self.pipeline in DYNAMIC else None
        # Keep packets for projects frozen before material decisions verifiable.
        self.bind_materials = bool(self.plan and self.plan.materials
                                   and "unresolved_media" in _read(self.project / PLAN))
        self.order = get_stage_order(manifest)
        _require(stage in self.order, "unknown stage")
        self.stage = stage
        self.spec = manifest["stages"][self.order.index(stage)]
        self.viewer_only = self.spec.get("review") == "blind"
        self.lean = self.spec.get("review") in {"final", "blind"}
        self.blind = self.spec.get("blind", stage == "compose")
        self.root = self.project / "reviews"
        self.folder = self.root / stage
        self.round = max((int(p.name) for p in self.folder.glob("[0-9]*") if p.name.isdigit()), default=0)

    @property
    def attempt(self):
        return self.folder / str(self.round)

    def _actor(self, actor, coordinator):
        _require(isinstance(actor, dict) and set(actor) == {"id", "context"}
                 and _text(actor["id"]) and actor["id"] == actor["id"].strip()
                 and actor["context"] == "fresh", "a fresh host agent ID is required")
        _require(actor["id"] != coordinator, "coordinator cannot perform a delegated role")
        for path in self.root.glob("*/*/*.json"):
            previous = _read(path)
            _require(actor["id"] not in (previous["actor"]["id"], previous.get("coordinator")),
                     "agent ID already used in this project")

    def _inputs(self):
        return _enforce_stage_prerequisites(
            self.project.parent, self.project.name, self.pipeline, self.stage, "completed",
            independent=True,
        )

    def _base(self, brief, inputs):
        allowed = {"request", "intent", "audience", "constraints", "assumptions"}
        _require(isinstance(brief, dict) and set(brief) <= allowed
                 and all(_text(brief.get(k)) for k in ("request", "intent", "audience"))
                 and all(isinstance(brief.get(k, []), list) and all(map(_text, brief.get(k, [])))
                         for k in ("constraints", "assumptions")), "invalid intake or private context")
        if self.plan:
            _require(brief == self.plan.brief(), "intake differs from the frozen plan")
        allowed_inputs = set(self.spec.get("required_artifacts_in", []))
        allowed_inputs.update(self.spec.get("optional_artifacts_in", []))
        if not self.plan:
            allowed_inputs.add("creative_strategy")
        context = {k: v for artifacts in inputs.values() for k, v in artifacts.items()
                   if k in allowed_inputs and k != "decision_log"}
        strategy = context.get("creative_strategy")
        if strategy:
            _require(all(brief[k] == strategy[k] for k in ("audience", "intent")),
                     "use the approved audience and intent")
        scope = {}
        if self.plan:
            scope["plan_id"] = self.marker["plan_id"]
            if self.plan.directed and self.stage == self.plan.visual_stage:
                from lib.visual_workflow import director_task
                scope["director"] = director_task(self.project, self.plan)
            if "artwork" in self.spec:
                scope["artwork"] = self.spec["artwork"]
            if self.stage == "compose" and self.plan.final_review and (checks := visual_tests(self.plan)):
                scope["visual_tests"] = checks
            if self.bind_materials and (self.stage == "compose" or "meta/materials" in self.spec["skills"]):
                from lib.material_inventory import approved_media_digest
                scope["approved_media"] = approved_media_digest(self.project)
            scope["target"] = self.plan.model_dump(include={
                "method", "runtime", "research", "core_strength", "success_test", "permissions",
                "duration_seconds", "resolution", "require_audio",
            })
        return _public({
            **scope, "pipeline": self.pipeline, "stage": self.stage, "brief": brief, "inputs": context,
            "playbook": self.marker.get("style_playbook"),
            "challenge": self.spec["acceptance_challenge"],
            "review_focus": self.spec["review_focus"], "success_criteria": self.spec["success_criteria"],
        })

    def criteria_packet(self, brief=None):
        """Send only this packet to the criteria designer, before producing work."""
        _require(self.spec.get("review") != "local", "Local steps do not require reviewer tasks")
        check_start(self.project, self.stage, resume=True,
                    new_round=bool(self.round and self.plan and self.plan.single_pass))
        if brief is None and self.plan:
            brief = self.plan.brief()
        return self._base(brief, self._inputs())

    def freeze(self, packet, criteria, *, host, coordinator, designer=None):
        """Freeze the designer's falsifiable tests and return the director packet."""
        capabilities = validate_host(host)
        _require(_text(coordinator) and coordinator == coordinator.strip(), "missing coordinator ID")
        _require(self.spec.get("review") != "local", "Local step")
        check_start(self.project, self.stage, new_round=True)
        if self.lean:
            _require(designer is None, "Lean criteria belong to the coordinator")
            designer = {"id": coordinator, "context": "coordinator"}
        else:
            self._actor(designer, coordinator)
        inputs = self._inputs()
        _require(isinstance(packet, dict) and packet == self._base(packet.get("brief"), inputs),
                 "criteria packet changed")
        _require(isinstance(criteria, dict) and criteria and "manifest" not in criteria,
                 "project-specific criteria required")
        for key, item in criteria.items():
            _require(_text(key) and isinstance(item, dict) and set(item) == {"test", "failure", "evidence"}
                     and all(map(_text, item.values())), "each criterion needs a test, failure and evidence")
        for key, test in packet.get("visual_tests", {}).items():
            _require(key not in criteria or criteria[key] == test, f"cannot replace frozen {key}")
        criteria = {**criteria, **packet.get("visual_tests", {})}
        # Bind to predecessor versions too, even when a revision produced identical text.
        parents = self._parents()
        if self.round:
            prior = _read(self.attempt / "criteria.json")
            if prior["packet"] == packet and prior["parents"] == parents and prior["criteria"] != criteria:
                dispute = self.attempt / "arbitration.json"
                _require(dispute.exists() and _read(dispute)["action"] == "redesign",
                         "changing frozen criteria requires independent arbitration")
        self.round += 1
        self.attempt.mkdir(parents=True, exist_ok=False)
        _save(self.attempt / "criteria.json", {
            "actor": designer, "host": capabilities["name"], "capabilities": capabilities,
            "coordinator": coordinator, "round": self.round,
            "project_id": self.project.name,
            "packet": packet, "criteria": criteria, "parents": parents,
        })
        from lib.techniques import choices
        return {**deepcopy(packet), "criteria": deepcopy(criteria), "skill": self.spec["skill"],
                "techniques": choices(self.spec),
                "skills": self.spec.get("skills", [self.spec["skill"]]),
                **{k: self.spec[k] for k in ("craft", "operations", "skill_contracts") if self.spec.get(k)},
                "produces": self.spec["produces"], "tools_available": self.spec.get("tools_available", [])}

    def _parents(self):
        return {name: _read(self.project / f"checkpoint_{name}.json")["review"]["packet_id"]
                for name in (self.plan.parents(self.stage) if self.plan else self.order[:self.order.index(self.stage)])}

    def _outputs(self, artifacts, *, prepare=False):
        """Give the viewer neutral media handles. Keep the mapping with the coordinator."""
        if self.stage != "compose":
            return {}
        if self.bind_materials:
            from lib.material_inventory import verify_materials
            verify_materials(self.project, self.plan)
        return export_records(self.project, artifacts, probe_plan=self.plan if prepare else None)

    def submit(self, director, artifacts, *, artwork=None):
        contract = _read(self.attempt / "criteria.json")
        check_start(self.project, self.stage, resume=True)
        if "approved_media" in contract["packet"]:
            from lib.material_inventory import approved_media_digest
            _require(approved_media_digest(self.project) == contract["packet"]["approved_media"],
                     "material decisions changed, restart with the current inputs")
        if self.lean:
            _require(director is None, "Lean work belongs to the coordinator")
            director = contract["actor"]
        else:
            self._actor(director, contract["coordinator"])
        _require(not (self.attempt / "submission.json").exists(), "submission already frozen")
        _require(all(k in artifacts for k in self.spec["produces"] if k != "decision_log"),
                 "missing declared stage output")
        extra = {}
        if self.plan and self.plan.directed and self.stage == self.plan.visual_stage != "compose":
            from lib.visual_workflow import build_token
            extra["visual_build"] = build_token(self.project, self.plan, artifacts)
        outputs = self._outputs(artifacts, prepare=True)
        if self.spec.get("artwork", {}).get("proof_per_export"):
            extra["study_times"] = self._check_artwork(outputs, artwork)
            extra["studies"] = artwork
        else:
            _require(artwork is None, "unexpected artwork")
        if outputs and self.blind:
            media = self.attempt / "media"
            media.mkdir(exist_ok=True)
            for alias, output in outputs.items():
                src = export_path(self.project, output["path"])
                try:
                    os.link(src, media / alias)
                except FileExistsError:
                    _require(fingerprint(media / alias) == output["sha256"], "stale media alias")
                except OSError:
                    shutil.copyfile(src, media / alias)
        _save(self.attempt / "submission.json", {
            "actor": director, "contract": _digest(contract), "content": _content(artifacts),
            "outputs": outputs, **extra,
        })

    def _check_artwork(self, outputs, studies):
        from lib.artwork import verify_studies
        try:
            return verify_studies(self.project, outputs, studies)
        except (ValueError, OSError, KeyError) as exc:
            raise CheckpointValidationError(f"Invalid artwork: {exc}") from exc

    def blind_packet(self):
        _require(self.blind, "blind viewing not scheduled")
        contract = _read(self.attempt / "criteria.json")
        submission = _read(self.attempt / "submission.json")
        return {"audience": contract["packet"]["brief"]["audience"], "media": list(submission["outputs"])}

    def record_blind(self, viewer, observations):
        """Freeze a first impression and timed observation for each alias before comparison."""
        aliases = self.blind_packet()["media"]
        contract = _read(self.attempt / "criteria.json")
        self._actor(viewer, contract["coordinator"])
        submission = _read(self.attempt / "submission.json")
        _require(isinstance(observations, dict) and set(observations) == set(aliases),
                 "blind observations required for every export")
        for alias, item in observations.items():
            output = submission["outputs"][alias]
            media = self.attempt / "media" / alias
            _require(media.is_file() and fingerprint(media) == output["sha256"], "blind media changed")
            _require(isinstance(item, dict) and _text(item.get("takeaway")) and _text(item.get("observation"))
                     and type(item.get("at_seconds")) in (float, int)
                     and 0 <= item["at_seconds"] < output["duration"], "invalid blind observation or timecode")
        _save(self.attempt / "blind.json", {"actor": viewer, "submission": _digest(submission),
                                           "observations": observations})
        if self.viewer_only:
            return self.blind_receipt()

    def blind_receipt(self):
        """Recover a viewing-only checkpoint receipt without asking for a verdict."""
        _require(self.viewer_only, "blind receipt cannot replace final review")
        return self._viewing_record(*self._bundle())

    def _viewing_record(self, contract, submission, blind):
        return {"kind": "blind", "round": self.round, "host": contract["host"],
                "packet_id": _digest([contract, submission, blind]),
                "observations": blind["observations"]}

    def _bundle(self):
        contract = _read(self.attempt / "criteria.json")
        submission = _read(self.attempt / "submission.json")
        # Records created before capability reports retain their original digest.
        if "capabilities" in contract:
            _require(validate_host(contract["capabilities"])["name"] == contract["host"],
                     "host identity changed")
        _require(contract["project_id"] == self.project.name and contract["packet"]["stage"] == self.stage
                 and submission["contract"] == _digest(contract) and contract["round"] == self.round,
                 "frozen contract changed")
        if self.plan and self.plan.directed and self.stage == self.plan.visual_stage != "compose":
            from lib.visual_workflow import build_token
            _require(submission.get("visual_build") == build_token(self.project, self.plan, submission["content"]),
                     "visual build changed after submission")
        if self.spec.get("artwork", {}).get("proof_per_export"):
            times = self._check_artwork(submission["outputs"], submission.get("studies"))
            _require(times == submission.get("study_times"), "study times changed")
        blind = None
        if self.blind:
            blind = _read(self.attempt / "blind.json")
            _require(blind["submission"] == _digest(submission), "blind submission changed")
        return contract, submission, blind

    def review_packet(self):
        _require(self.spec.get("review") not in {"local", "blind"}, "final review not scheduled")
        contract, submission, blind = self._bundle()
        packet = {**contract["packet"], "criteria": contract["criteria"],
                  "packet_id": _digest([contract, submission, blind]),
                  "work": _public({k: submission["content"][k] for k in self.spec["produces"]
                                   if k != "decision_log"})}
        if "studies" in submission:
            # Keep the author's verdict out of the independent assessment.
            packet["study_times"] = submission["study_times"]
            def sheet(study):
                return f"artwork/{study['proof']}/sheet.png"
            if self.plan.visual_process:
                from lib.visual_workflow import require_render
                data, _, _ = require_render(self.project, self.plan)
                packet["scene_times"] = {k: [b["at"] for b in staging["beats"]]
                                         for k, staging in data["staging"].items()}
                packet["frame_studies"] = {
                    path: {key: sheet(entry) for key, entry in scenes.items()}
                    for path, scenes in submission["studies"].items()
                }
            else:
                packet["frame_studies"] = {path: sheet(s) for path, s in submission["studies"].items()}
        if self.plan and self.stage == "research":
            from lib.material_inventory import inventory, validate_findings
            notes = packet["work"]["evidence_notes"]
            validate_findings(self.project, notes)
            ids = {row["source"] for row in notes["findings"]}
            packet["evidence_sources"] = {entry["id"]: entry["path"] for entry in inventory(self.project)
                                          if entry["id"] in ids}
        if self.stage == "compose":
            # Preserve the technical status, omit the proposed disposition.
            packet["work"]["final_review"].pop("recommended_action", None)
        if blind:
            packet["blind"] = {key: {**item, "path": submission["outputs"][key]["path"]}
                               for key, item in blind["observations"].items()}
        return packet

    def record(self, reviewer, result):
        """Seal the reviewer's response. The returned object is checkpoint.review."""
        contract = _read(self.attempt / "criteria.json")
        self._actor(reviewer, contract["coordinator"])
        packet = self.review_packet()
        _require(isinstance(result, dict) and result.get("packet_id") == packet["packet_id"], "wrong packet ID")
        _require(_text(result.get("counterevidence")), "describe the counterevidence sought")
        checks = result.get("checks")
        _require(isinstance(checks, dict) and set(checks) == {"manifest", *packet["criteria"]},
                 "cover the manifest and every frozen criterion")
        for check in checks.values():
            _require(isinstance(check, dict) and check.get("result") in ("pass", "fail", "unknown")
                     and _text(check.get("evidence")), "missing result or evidence")
        visual = packet.get("visual_tests", {})
        if visual:
            outputs = _read(self.attempt / "submission.json")["outputs"]
        for key in visual:
            if checks[key]["result"] == "pass":
                _require(supported(key, checks[key].get("samples"), outputs, packet.get("study_times")),
                         f"{key} requires distinct timed samples for each export")
                for scene, times in packet.get("scene_times", {}).items():
                    for output in outputs.values():
                        _require(any(s["output_path"] == output["path"] and s["at_seconds"] in times
                                     for s in checks[key]["samples"]), f"{key}: missing evidence for {scene}")
        failed = sum(c["result"] != "pass" for c in checks.values())
        decision = result.get("decision")
        _require(decision in ("pass", "revise", "needs_evidence") and (decision == "pass") == (failed == 0),
                 "decision contradicts evidence")
        if failed:
            _require(result.get("return_to") in self.order[:self.order.index(self.stage)+1]
                     and _text(result.get("next_change")), "invalid return_to or missing next_change")
        else:
            _require("return_to" not in result, "pass cannot request a revision")
        if self.stage == "research":
            points = (packet["work"]["evidence_notes"]["findings"] if self.plan
                      else packet["work"]["research_brief"]["data_points"])
            claims = {point["claim"] for point in points}
            sources = result.get("source_checks")
            _require(isinstance(sources, list) and sources and all(
                isinstance(source, dict) and all(_text(source.get(k)) for k in ("claim", "locator", "finding"))
                and source.get("result") in ("supported", "contradicted", "unverified")
                and (failed or source["result"] == "supported") for source in sources
            ) and any(source["claim"] in claims for source in sources),
                "research requires independent source checks tied to the submitted claims")
        if self.blind:
            comparison = result.get("comparison")
            _require(isinstance(comparison, dict) and comparison.keys() == packet["blind"].keys()
                     and all(map(_text, comparison.values())), "compare each blind observation with the test")
        if self.stage == "compose":
            strength = result.get("creative_strength")
            _require(isinstance(strength, dict) and strength.get("verdict") in
                     ("holds", "execution_gap", "strategy_gap"), "missing creative_strength verdict")
            if strength["verdict"] != "holds":
                _require(failed and strength.get("return_to") == result.get("return_to"),
                         "conflicting creative verdict or revision route")
        review = {**result, "actor": reviewer, "round": self.round, "critical": failed,
                  "host": contract["host"], "criteria": packet["criteria"]}
        if "capabilities" in contract:
            review["dispatch"] = contract["capabilities"]["dispatch"]
        if self.blind:
            review["observations"] = packet["blind"]
        _save(self.attempt / "verdict.json", review)
        return review

    def arbitrate(self, arbiter, *, action, reason, evidence):
        """Record an independent dispute resolution. It cannot turn a rejection into a pass."""
        contract = _read(self.attempt / "criteria.json")
        self._actor(arbiter, contract["coordinator"])
        check_arbitration(self.project, self.stage)
        verdict = _read(self.attempt / "verdict.json")
        _require(action in ("revise", "redesign", "recheck", "escalate")
                 and _text(reason) and _text(evidence), "invalid arbitration")
        _save(self.attempt / "arbitration.json", {
            "actor": arbiter, "packet_id": verdict["packet_id"], "action": action,
            "reason": reason, "evidence": evidence,
        })

    def verify(self, checkpoint, inputs):
        """Recheck a verdict against the current approval chain and the actual files."""
        review = checkpoint.get("review")
        _require(not (self.attempt / "retired").exists(), "review retired by a send-back")
        if not self.viewer_only:
            _require(review and review == _read(self.attempt / "verdict.json"), "sealed reviewer verdict required")
        contract, submission, blind = self._bundle()
        actors = [contract["actor"], submission["actor"]]
        if self.viewer_only:
            _require(review == self._viewing_record(contract, submission, blind), "blind viewing receipt required")
        else:
            _require(review.get("packet_id") == _digest([contract, submission, blind]), "review packet changed")
            actors.append(review["actor"])
        if self.lean:
            coordinator = {"id": contract["coordinator"], "context": "coordinator"}
            _require(actors[0] == actors[1] == coordinator, "creator changed")
            actors = actors[2:]
        if blind:
            actors.append(blind["actor"])
        _require(all(actor.get("context") == "fresh" and _text(actor.get("id")) for actor in actors)
                 and len({actor["id"] for actor in actors} | {contract["coordinator"]}) == len(actors) + 1,
                 "each role requires a separate fresh agent")
        base = contract["packet"]
        _require(base == self._base(base["brief"], inputs) and contract["parents"] == self._parents(),
                 "upstream review or inputs changed")
        if self.viewer_only:
            artifacts = checkpoint["artifacts"]
            _require(_content(artifacts) == submission["content"], "viewed artifact changed")
            _require(self._outputs(artifacts) == submission["outputs"], "export bytes changed")
            return None
        advancing = checkpoint["status"] in ("completed", "awaiting_human")
        _require(advancing == (review["decision"] == "pass"), "independent review did not pass")
        _require(not advancing or not (self.attempt / "arbitration.json").exists(),
                 "disputed work requires a fresh independent review")
        artifacts = checkpoint["artifacts"]
        content = _content(artifacts)
        if self.stage == "compose":
            check = artifacts["final_review"]["checks"].get("creative_strength")
            _require(check == review["creative_strength"], "creative verdict changed")
            if check.get("return_to"):
                _require(check["return_to"] == review.get("return_to"), "conflicting revision routes")
            if not advancing:
                # Adding a failed creative verdict may downgrade technical success.
                for key in ("status", "recommended_action"):
                    content["final_review"].pop(key, None)
                    submission["content"]["final_review"].pop(key, None)
            _require(self._outputs(artifacts) == submission["outputs"], "export bytes changed")
        _require(content == submission["content"], "reviewed artifact changed")
        return review.get("return_to")
