"""Check every skill against its intended scope, without loading the guides into prompts."""
import re

from lib.paths import REPO_ROOT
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
    "reviewer": "review criteria",
    "onboarding": "exploration",
    "capability-extension": "maintenance",
    "skill-creator": "maintenance",
}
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
    techniques = index()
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
    if files != set(rows):
        raise ValueError(f"Missing or unclassified skills: {sorted(files ^ set(rows))}")
    return rows, len(techniques)


def report():
    from lib.techniques import index
    from lib.operation_contracts import contract, operation_map
    from tools.tool_registry import registry
    rows, count = audit()
    lines = [
        "# Auto skill coverage", "",
        "Generated with `python -m lib.skill_audit` after changes to the catalog or technique registry.",
        f"Checked {len(rows)} guides and {count} independent techniques.",
        "This checks routing and dependencies. Creative quality and live provider availability require separate review.",
        "", "| Guide | Scope | ID or owner |", "| --- | --- | --- |",
    ]
    for guide, (scope, key) in sorted(rows.items()):
        lines.append(f"| [{guide}](../skills/{guide}.md) | {scope} | {key} |")
    lines += ["", "## Independent techniques", "",
              "Select a method and its rejection condition from the [registry](../skills/techniques.json).",
              "", "| Skill | Technique |", "| --- | --- |"]
    for name, item in sorted(index().items()):
        lines.append(f"| {item['skill']} | {name} |")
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
