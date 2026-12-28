"""Run with python -m scripts.director_schemas from the repository root."""

import json

from lib.director.contracts import SCHEMAS
from lib.paths import REPO_ROOT

if __name__ == "__main__":
    root = REPO_ROOT / "schemas/director"
    root.mkdir(exist_ok=True, parents=True)
    for key, model in SCHEMAS.items():
        (root / f"{key}.schema.json").write_text(
            json.dumps(model.model_json_schema(), indent=2) + "\n", encoding="utf-8"
        )
