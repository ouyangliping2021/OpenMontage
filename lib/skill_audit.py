"""Check every skill against its intended scope, without loading the guides into prompts."""
from collections import defaultdict
import re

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

# Explicit workflow redirects in shared instructions can override the host even
# when no director is registered. Technical examples and artifact names are fine.
_REDIRECT = re.compile(
    r"skills/pipelines/|pipeline_defs/|\b(?:asset|compose|proposal|publish|research|scene|script)-directors?\b"
    r"|(?<!not )(?<!never )\b(?:enter|start|run|switch to|use|route to) (?:either )?(?:the |a )?"
    r"(?:`?[\w-]+`? (?:or `?[\w-]+`? )?)?pipeline\b"
    r"|\b(?:re-?run (?:the )?proposal|proposal stage must|must be (?:set|locked) at proposal)\b"
    r"|\b(?:auto-routes to Remotion|Remotion is the default composition engine)\b",
    re.IGNORECASE,
)


def check_guidance(source, text):
    """Flag common fixed-workflow directives without calling a model."""
    match = _REDIRECT.search(" ".join(text.split()))
    if match:
        raise ValueError(f"Fixed workflow instruction in {source}: {match.group()}")


def _check_tools(registry):
    from jsonschema import Draft202012Validator
    from lib.operation_contracts import contract, operation_map

    # Use static fields only. get_info() can probe remote providers and runtimes.
    guides = set()
    for name in registry.list_all():
        tool = registry.get(name)
        guides.update(tool.agent_skills or [])
        operations = operation_map(tool)
        if not operations:
            raise ValueError(f"No executable operation for {name}")
        for op in operations:
            spec = contract(tool, op)
            if not all(spec.get(k) for k in ("verify", "revise", "cost", "inputs", "data")):
                raise ValueError(f"Incomplete contract for {name}.{op}")
            if Draft202012Validator(spec["data"]).is_valid({"provider": "metadata_only"}):
                raise ValueError(f"Missing required result for {name}.{op}")
        for field in ("input_schema", "output_schema", "best_for", "not_good_for",
                      "capabilities", "supports", "user_visible_verification"):
            check_guidance(f"{name}.{field}", str(getattr(tool, field, "")))
    for guide in sorted(guides):
        root = REPO_ROOT / ".agents/skills"
        path = root / guide / "SKILL.md"
        if not path.is_file():
            path = root / f"{guide}.md"
        check_guidance(guide, path.read_text(encoding="utf-8"))


def audit():
    from tools.tool_registry import registry
    registry.ensure_discovered()
    _check_tools(registry)
    from lib.techniques import index
    techniques, recipes = index()
    for name, item in techniques.items():
        if item["skill"] not in catalog():
            raise ValueError(f"Unknown skill for {name}")
        check_guidance(name, str(item))
    files = {str(p.relative_to(REPO_ROOT / "skills").with_suffix("")).replace("\\", "/")
             for p in (REPO_ROOT / "skills").rglob("*.md") if p.name != "INDEX.md"}
    rows = {}
    for name, contract in catalog().items():
        skill = contract["skill"]
        if skill in rows or skill.startswith("pipelines/") or contract["category"] not in {"capability", "method"}:
            raise ValueError(f"Invalid reusable skill {skill}")
        check_guidance(skill, (REPO_ROOT / "skills" / f"{skill}.md").read_text(encoding="utf-8"))
        check_guidance(name, str(contract))
        if any(not contract.get(key) or len(set(contract[key])) != len(contract[key])
               for key in ("input_fields", "fields")):
            raise ValueError(f"{name} needs distinct result fields")
        for field in ["inputs", "output", "verify", "use", "revise"]:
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
        for spec in manifest["stages"]:
            if not recipes[spec["skill"]].keys() <= set(spec.get("craft", [])):
                raise ValueError(f"Technique not assigned to {name}/{spec['name']}")
            if not spec.get("craft") or set(spec["craft"]) - catalog().keys():
                raise ValueError(f"Invalid craft in {name}/{spec['name']}")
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
        "The audit also scans reusable guides, registered tool metadata and linked Layer 3 guides",
        "for common fixed-workflow redirects. This wording check cannot prove semantic compatibility.", "",
        "| Guide | Scope | ID or owner |", "| --- | --- | --- |",
    ]
    for guide, (scope, key) in sorted(rows.items()):
        lines.append(f"| [{guide}](../skills/{guide}.md) | {scope} | {key} |")
    from lib.techniques import index
    techniques, recipes = index()
    lines += ["", "## Independent techniques", "",
              f"{len(techniques)} separately selectable methods across {len(recipes)} workflow guides.",
              "Only the method and rejection condition extend the selected skill.",
              "", "| Guide | Skill | Technique |", "| --- | --- | --- |"]
    for guide, items in sorted(recipes.items()):
        for skill, name in items.items():
            lines.append(f"| [{guide}](../skills/{guide}.md#independent-techniques) | {skill} | {name} |")
    from lib.operation_contracts import contract, operation_map
    from tools.tool_registry import registry
    lines += ["", "## Shared craft assignments", "",
              "Stage IDs select applicable techniques. Director ownership and approval stay in the manifest.",
              "", "| Pipeline | Stage | Reusable IDs |", "| --- | --- | --- |"]
    for pipeline in sorted(set(list_pipelines()) - {"framework-smoke"}):
        for spec in load_pipeline_readonly(pipeline)["stages"]:
            lines.append(f"| {pipeline} | {spec['name']} | {', '.join(spec['craft'])} |")
    choices = {name: sorted(operation_map(registry.get(name))) for name in sorted(registry.list_all())}
    lines += ["", "## Tool operations", "",
              f"{len(choices)} registered tools expose {sum(map(len, choices.values()))} operation contracts.",
              "Inspect one with `python -m lib.production contract TOOL OPERATION`.",
              "See [independent work](ATOMIC_WORK.md) for instructions and limitations.",
              "Required fields are listed below. / separates alternatives. Inspect the schema for conditional rules.",
              "", "| Tool | Operation | Required inputs | Required result |", "| --- | --- | --- | --- |"]

    def keys(schema):
        fields = list(schema.get("required", []))
        for rule in [schema, *schema.get("allOf", [])]:
            groups = [" + ".join(group.get("required", [])) for group in rule.get("anyOf", [])]
            if groups:
                fields.append("(" + " / ".join(groups) + ")")
        return ", ".join(fields) or "—"

    for name, operations in choices.items():
        for op in operations:
            spec = contract(registry.get(name), op)
            lines.append(f"| {name} | {op} | {keys(spec['inputs'])} | {keys(spec['data'])} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(report(), end="")
