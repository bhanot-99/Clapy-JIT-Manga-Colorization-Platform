"""scripts/export_openapi.py

Purpose: Export the FastAPI app's OpenAPI schema to a static JSON file
         (phases.md P6.17). Run after any router change so docs/openapi.json
         stays in sync -- not wired into CI yet, no CI pipeline exists in
         this repo.
PRD: —
Phase: P6.17

Usage:
    python scripts/export_openapi.py [output_path]
    make export-openapi
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT / "backend"))

from src.main import create_app  # noqa: E402


def main() -> None:
    """Write the app's OpenAPI schema to *output_path* (default docs/openapi.json)."""
    output_path = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else _REPO_ROOT / "docs" / "openapi.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    app = create_app()
    schema = app.openapi()
    output_path.write_text(json.dumps(schema, indent=2) + "\n")

    print(f"Wrote OpenAPI schema ({len(schema.get('paths', {}))} paths) to {output_path}")


if __name__ == "__main__":
    main()
