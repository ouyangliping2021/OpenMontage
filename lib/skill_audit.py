"""Check every skill against its intended scope, without loading the guides into prompts."""
from collections import defaultdict

from lib.paths import REPO_ROOT
from lib.pipeline_loader import list_pipelines, load_pipeline_readonly
from lib.production_plan import catalog

# Coordination protocols never authorize a production step or tool.
PROTOCOLS = {
    "acceptance-criteria": "design",
    "audience-blind-review": "blind viewing",
    "multi-agent-orchestration": "dispatch",
    "context-isolation": "dispatch",
    "minimax-code": "MiniMax Code",
    "checkpoint-protocol": "persistence",
    "review-arbitration": "disputes",
    "reviewer": "fixed review",
    "onboarding": "exploration",
    "capability-extension": "maintenance",
    "skill-creator": "maintenance",
}
LEGACY = {"pipelines/" + p + "/idea-director" for p in ("animation", "cinematic", "explainer")}


def audit():
    from tools.tool_registry import registry
    registry.ensure_discovered()
    files = {str(p.relative_to(REPO_ROOT / "skills").with_suffix("")).replace("\\", "/")
             for p in (REPO_ROOT / "skills").rglob("*.md") if p.name != "INDEX.md"}
    rows = {}
    for name, contract in catalog().items():
        skill = contract["skill"]
        if skill in rows or skill.startswith("pipelines/") or contract["category"] not in {"capability", "method"}:
            raise ValueError(f"Invalid reusable skill {skill}")
        for field in ["inputs", "output", "verify", "use"]:
            if not contract.get(field):
                raise ValueError(f"{name} needs {field}")
        for tool in contract.get("tools", []):
            if tool not in {"web_search", "web_fetch"} and not registry.get(tool):
                raise ValueError(f"{name} references unknown tool {tool}")
        rows[skill] = (contract["category"], name)
    for key, role in PROTOCOLS.items():
        rows["meta/" + key] = ("protocol", role)
    used = defaultdict(set)
    stages = 0
    for name in sorted(set(list_pipelines()) - {"framework-smoke"}):
        manifest = load_pipeline_readonly(name)
        stages += len(manifest["stages"])
        for item in manifest["stages"] + [manifest["orchestration"]]:
            used[item["skill"]].add(name)
        for skill in manifest["required_skills"]:
            used[skill].add(name)
    for skill, names in used.items():
        if skill.startswith("pipelines/"):
            rows[skill] = ("pipeline", ", ".join(sorted(names)))
    for skill in LEGACY:
        if skill not in used:
            rows[skill] = ("pipeline", "legacy example only")
    if files != set(rows) or set(used) - files:
        raise ValueError(f"Missing or unclassified skills: {sorted(files ^ set(rows) | (set(used) - files))}")
    return rows, stages


def report():
    rows, stages = audit()
    lines = [
        "# Skill coverage", "",
        "Generated with `python -m lib.skill_audit`. Run it again after changing the catalog or a manifest.",
        f"Checked {len(rows)} guides and {stages} named pipeline stages. This is a routing and dependency check.",
        "It cannot judge creative quality or provider availability.", "",
        "Auto and Direct select capabilities and methods by ID. Fixed directors may consult them too.",
        "Protocols apply by responsibility. Pipeline guides apply only in their named workflow.",
        "Layer 3 vendor instructions remain tool dependencies, checked by the agent-skill pointer tests.", "",
        "| Guide | Scope | ID or owner |", "| --- | --- | --- |",
    ]
    for guide, (scope, key) in sorted(rows.items()):
        lines.append(f"| [{guide}](../skills/{guide}.md) | {scope} | {key} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(report(), end="")
