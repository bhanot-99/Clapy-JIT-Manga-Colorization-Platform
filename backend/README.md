# Backend (Python / Poetry)

## Setup

```bash
# Option A: Poetry (recommended)
poetry install
poetry run uvicorn src.main:app --reload --host 0.0.0.0 --port 8000

# Option B: plain pip + venv
python3 -m venv .venv
source .venv/bin/activate
pip install -e .[dev]
uvicorn src.main:app --reload --host 0.0.0.0 --port 8000
```

## Test

```bash
poetry run pytest
poetry run pytest -k "test_health"   # single test
poetry run pytest --cov=src
```

## Lint

```bash
poetry run ruff check src tests
poetry run black --check src tests
poetry run mypy src
```

## Layout

See `/Architecture.md` §5 for the full tree.
