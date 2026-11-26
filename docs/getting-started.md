# Get started

Create a selection in a Jupyter notebook.
Display the selection form as the last expression in a cell:

```python
import climakitae as ck
import climakitaegui as ckg

selection = ckg.Select()
selection.show()
```

Choose one downscaling method and set the query fields.
Then retrieve the dataset:

```python
dataset = selection.retrieve()
```

The selection returns one dataset and one variable ID:

```python
variable_id = next(iter(selection.variable_ids_by_activity.values()))
data = dataset[variable_id]
```

The selection maps its downscaling method to one activity ID.
This keeps WRF and LOCA2 from running in the same query.
Do not select a variable by taking the first item in the dataset.

Load or plot the selected `DataArray`:

```python
ck.load(data)
ckg.view(data)
```

## Use the browser app

Start the browser app with `climakitaegui`.
It opens a local page on `127.0.0.1:5006`.
Each browser session has an independent selection and retrieval state.

The browser app currently supports selection and data retrieval.
Warming, threshold, and time-series explorer views remain notebook-only.

Climate data can take time to retrieve.
Use a small area and time range while you test a query.
See the [explorer guide](explorers.md) for warming, threshold, and time-series workflows.
