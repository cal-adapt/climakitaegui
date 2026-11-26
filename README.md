# climakitaegui

`climakitaegui` provides selection and plotting tools for `climakitae`.
Use it in Jupyter notebooks with the `ClimateData` backend.

## Install

Use Python 3.12 or 3.13.

```bash
uv add climakitaegui
```

For local development, see the [installation guide](docs/installation.md).

## Quick start

```python
import climakitae as ck
import climakitaegui as ckg

selection = ckg.Select()
selection.show()
```

Choose one downscaling method and set the query fields.
Then retrieve the dataset and select its configured variable:

```python
dataset = selection.retrieve()
variable_id = next(iter(selection.variable_ids_by_activity.values()))
data = dataset[variable_id]

ck.load(data)
ckg.view(data)
```

The [documentation](https://climakitaegui.readthedocs.io/) includes
installation steps, explorer guidance, and API references.

Start the browser app with:

```bash
climakitaegui
```

The browser app supports data selection and retrieval.
Explorer browser views are not yet available.

## Development

```bash
uv sync --locked
uv run --locked python -m pytest test --no-header -q
uv run --locked climakitaegui
```

See the [contributor guide](docs/contributing.md) for formatting, docs, and
release commands.
