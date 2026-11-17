Climakitaegui
=============
A python toolkit for adding graphical user interface and visualization tools to the [Climakitae python package](https://github.com/cal-adapt/climakitae). It does not work standalone - climakitae needs to be installed as well.

**Note:** This package is in active development and should be considered a work in progress. 

Documentation
-------------
Check out the official documentation on ReadTheDocs: https://climakitaegui.readthedocs.io/en/latest/ 

Installation
------------

Use Python 3.12 or 3.13. Install the published package with uv:

```
uv add climakitaegui
```

You can also install it with pip:

```
pip install climakitaegui
```

For local development, run these commands from the repository root:

```
uv sync --locked
uv sync --locked --extra docs
uv run --locked python -m pytest test --no-header -vv
```

The package requires `climakitae==1.6.0`. Package installation resolves this dependency
from its published metadata. It does not require the repository's `uv.lock` file.

Basic Usage
-----------

```
import climakitae as ck                           # Import the base climakitae package
import climakitaegui as ckg                       # Import the climakitaegui package
selections = ckg.Select()                         # Initialize selections object
selections.show()                                 # Pull up selections GUI to make data settings
ds = selections.retrieve()                        # Retrieve a lazy xarray.Dataset
data = ds[next(iter(ds.data_vars))]               # Select the variable as a DataArray
data = ck.load(data)                              # Read the data into memory
ckg.view(data)                                    # Generate a basic visualization of the data
```

`ck.load()` and `ckg.view()` accept one `xarray.DataArray`, not a Dataset.

Selection notes
---------------
Area clipping uses the backend's `all_touched=True` setting. Grid cells touched
by the selected area can be included even when their centers are outside it.

Station-adjusted WRF data uses HDP observations, not the HadISD observations
used by the legacy selector. The backend drops leap days by default.

Release note
------------
Warming-level labels now use the 1850–1900 reference. Anomaly maps compare
each target window with the selected historical (0.8 degC) or present day
(1.5 deg C) reference window. This replaces the legacy 1981–2010 anomaly
baseline.

LOCA2 warming calculations can take much longer than three minutes.
Select the runtime confirmation checkbox before calling `calculate()`.
For notebook use without the panel, set
`explorer.wl_params.loca2_runtime_acknowledged = True` before calculation.
This confirms the warning; it does not change the calculation or impose a timeout.

The selector does not offer WRF models without a-priori bias adjustment
(CESM2, CNRM-ESM2-1, and FGOALS-g3). The backend rejects these models by default.
The selector also does not offer a combined WRF and LOCA2 ("Dynamical+Statistical")
option. Select one downscaling method for each analysis.

Time-series explorer
--------------------
Use an explicit variable from the `ClimateData` Dataset.
This example selects one WRF grid cell:

```python
from climakitaegui.explore.timeseries import TimeSeries

# Select one grid cell from a retrieved ClimateData Dataset.
explorer = TimeSeries(data.isel(x=0, y=0), variable="t2", anomaly=False)
explorer.explore()
transformed = explorer.output_current()
```

For an existing GUI selection, set `selections.area_average = "Yes"`.
Then call `TimeSeries.from_selection(selections, anomaly=False)`.
This retrieves data through the GUI's `ClimateData` adapter.
The explorer also accepts a `DataArray`, without a separate variable argument.
It preserves simulation labels and does not average simulations together.

Anomalies default to the 1981-2010 reference period, unlike warming-level anomalies.
Include that period, select another reference range, or disable anomalies.
An empty reference range raises an error.
Missing reference values remain missing for each simulation.
Monthly reference means and running means use month-length weights.
Yearly extreme statistics use years starting in September.
These controls do not retrieve missing historical data automatically.

The agnostic explorer was removed because its backend feature was dropped.
There is no replacement agnostic API.
The temporary `DataParametersWithPanes` alias was also removed.
Use `ClimateDataSelection` or `Select` instead.

LOCA2 General Use Projections
-----------------------------
LOCA2 selections use only the five Cal-Adapt General Use Projections (GUPs).
Each GUP is one model and one member:

| Model | Member |
|---|---|
| ACCESS-CM2 | r1i1p1f1 |
| EC-Earth3 | r1i1p1f1 |
| FGOALS-g3 | r1i1p1f1 |
| MIROC6 | r1i1p1f1 |
| MPI-ESM1-2-HR | r3i1p1f1 |

If you select no LOCA2 model, the GUI uses all five GUPs.
If you select a model that is not a GUP, the GUI raises a `ValueError`.
The GUI removes other members of the selected models after the lazy retrieval.
The backend still opens the stores of those other members.

GUPs are a minimum starting set. They may not capture the full range of extremes.
Their coverage at fixed warming levels was not established by the sources.
A later release can add an advanced option for more projections or the full ensemble.
See the [research notes](docs/loca2-reduced-ensemble-guidance.md) for sources and limitations.

Links
-----
* PyPI releases: https://pypi.org/project/climakitaegui/
* Source code: https://github.com/cal-adapt/climakitaegui
* Issue tracker: https://github.com/cal-adapt/climakitaegui/issues

Contributors
------------
[![Contributors](https://contrib.rocks/image?repo=cal-adapt/climakitaegui)](https://github.com/cal-adapt/climakitaegui/graphs/contributors)
