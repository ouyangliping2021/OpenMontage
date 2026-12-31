"""Run a single registry tool without creating a project or advancing a workflow."""

import argparse
import json
from pathlib import Path
import sys

from lib.production_policy import PolicyDenied
from tools.tool_registry import registry
from tools.web import WEB_TOOLS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", choices=(*WEB_TOOLS, "browser-use"))
    parser.add_argument("input", nargs="?", default="-", help="JSON object, JSON file or - for stdin")
    args = parser.parse_args()
    name = args.tool.replace("-", "_")
    registry.ensure_discovered("tools.web")
    try:
        raw = args.input
        if raw == "-":
            raw = sys.stdin.read()
        elif not raw.lstrip().startswith("{"):
            raw = Path(raw).read_text(encoding="utf-8")
        inputs = json.loads(raw)
        if not isinstance(inputs, dict):
            raise ValueError("Expected a JSON object")
        result = registry.get(name).execute(inputs)
        if not result.success:
            raise ValueError(result.error)
    except (OSError, ValueError, PolicyDenied) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result.data, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
