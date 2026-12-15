# unmhtml

## Development

```bash
uv sync --extra test
uv run pytest
uv run ruff check .
uv run ruff format .
```

## Releases

Only bump versions when explicitly asked to prepare a release.
Update `version` in `pyproject.toml` and `__version__` in
`unmhtml/__init__.py` together. Publishing runs automatically
from a GitHub release.
