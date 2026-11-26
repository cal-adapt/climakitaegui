# Install climakitaegui

`climakitaegui` requires Python 3.12 or 3.13.
It installs the matching `climakitae` dependency.

## Install for notebook use

Add the package to a `uv` project:

```bash
uv add climakitaegui
```

You can also install it with pip:

```bash
python -m pip install climakitaegui
```

## Set up local development

Clone the repository and enter its directory.
Then install the locked dependencies:

```bash
uv sync --locked
```

Install the documentation tools when you need to build the site:

```bash
uv sync --locked --extra docs
```

Run the test suite with:

```bash
uv run --locked python -m pytest test --no-header -q
```

Start the browser app from the repository with:

```bash
uv run --locked climakitaegui
```

The old wiki pages describe conda installs for earlier releases.
Those steps do not apply to the current package.
Use these instructions instead.
