# Get started

Create a selection in a Jupyter notebook.
Display the selection form as the last expression in a cell:

```python
import climakitae as ck
import climakitaegui as ckg

selection = ckg.Select()
selection.show()
```

The default view uses warming levels and starts at 0.8 degrees C.
Enable **Advanced options** to select a time range and scenarios.
You can also start with `ckg.Select(advanced=True)`.

Type in **Location selection** to search boundary names.
Select one county or several counties.
The location options and map update when you change the selection.

The GUI does not offer stations, coordinate boxes, or warming-window controls.
Use `ClimateDataSelection` for programmatic station and coordinate queries.
Set `warming_level_window` programmatically when you need a different window.

Initialize Panel before displaying the GUI in a VS Code notebook:

```python
import panel as pn

pn.extension(comms="ipywidgets")
```

The package includes `jupyter-bokeh` for this communication channel.
After you update the kernel environment, restart the kernel and run the initialization cell again.

Choose one downscaling method and set the query fields.
Then click **Retrieve data** below the form.
The form shows the dataset or the error message.
After a successful retrieval, use `selection.dataset` and `selection.data`.

You can also retrieve the dataset in code:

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
