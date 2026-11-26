# Contributing

Use Python 3.12 or 3.13.
Install dependencies with `uv sync --locked`.

## Validate changes

Format code with:

```bash
uv run --locked black climakitaegui test
uv run --locked isort --profile black climakitaegui test
```

Check formatting and imports with:

```bash
uv run --locked black --check climakitaegui test
uv run --locked isort --check-only --profile black climakitaegui test
```

Run the offline test suite with:

```bash
uv run --locked python -m pytest -m "not advanced" test --no-header -q
```

Build the documentation with:

```bash
uv sync --locked --extra docs
uv run --locked mkdocs build --strict
```

## Version and release

The project stores its version in `pyproject.toml`.
Update that version for each release.
Create a Git tag with the same value.
The release workflow rejects a tag that does not match the project version.

Keep the version in `pyproject.toml` static.
The repository tags do not follow the current branch history.
Git-derived versioning can therefore report an older version.

The PyPI release workflow uses trusted publishing.
Configure the `pypi` GitHub environment and its PyPI publisher before release.
Use the manual TestPyPI workflow to check a package before a production release.
