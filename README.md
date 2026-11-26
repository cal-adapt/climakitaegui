# climakitaegui

`climakitaegui` provides selection and plotting tools for `climakitae`.
Use it in Jupyter notebooks with the `ClimateData` backend.
Open [climakitaegui.ipynb](climakitaegui.ipynb) to start the GUI in a notebook.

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
Then click **Retrieve data** below the form.
The form shows the dataset and stores it in `selection.dataset`.
`selection.data` holds the selected variable:

```python
data = selection.data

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
