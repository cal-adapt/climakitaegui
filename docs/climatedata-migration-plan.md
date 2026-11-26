# ClimateData and uv migration plan

Status: Backend qualification and packaging migration are complete. The session adapter is complete. Established GUI workflow migration remains.

Decision date: November 13, 2026.

Tracking: `climakitae-d91.5`, under the existing `climakitae-d91` migration epic.
The Beads database remains in the `climakitae` repository.

## Outcome and scope

Replace `DataParameters` and legacy retrieval throughout the established Panel GUI.
Move package metadata and installation to `pyproject.toml` and uv.
Support notebooks and standalone browser use equally.
Deliver one integrated major-release changeset without intermediate migration stages or a selectable legacy retrieval backend.

All implementation stays in `climakitaegui`.
The backend must be a released `climakitae` distribution.
Missing required public interfaces block release; this plan does not authorize upstream changes.
Existing legacy analysis helpers may remain only when independent of `DataParameters` and legacy retrieval.

Python interface breaks are permitted when documented.
Adopt `ClimateData` scientific defaults rather than reproduce legacy defaults.
Document actual scientific-result changes, including model membership and units where they differ.

Required platforms: Linux, Python 3.12 and 3.13.
Add newer Python versions only after their checks pass.
Linux architecture coverage must match the verified CI environment; this plan does not claim every Linux architecture.

### Exclusions

- A desktop application or adoption of the untracked prototype.
- A general GUI redesign or new analysis workflows.
- New catalogs beyond those needed for established workflows.
- New hosting infrastructure or authentication.
- Removal of every legacy `climakitae` import.
- macOS or Windows support commitments.
- Immediate termination guarantees for backend computation.

Preserve the existing modified package initializer and untracked prototype material.
The draft [GUI requirements](../gui_prd.md) are reference material, not the approved scope.
Do not absorb unrelated changes or run prototype tests as migration acceptance evidence.

## Evidence and current state

Repository inspection established the following facts:

| Area | Evidence | Migration consequence |
|---|---|---|
| Selector | [data_interface.py](../climakitaegui/core/data_interface.py), line 228 | `DataParametersWithPanes` inherits `DataParameters`; replace inherited state and watchers. |
| Map | [data_interface.py](../climakitaegui/core/data_interface.py), lines 10 and 106 | Replace the private `_get_subarea` dependency. |
| Plot input | [data_view.py](../climakitaegui/core/data_view.py), line 44 | Existing plots expect `DataArray`; select variables explicitly from the new result contract. |
| Warming | [warming.py](../climakitaegui/explore/warming.py), lines 8-22 | Audit legacy services and inherited behavior, not just direct selector imports. |
| Time series | [timeseries.py](../climakitaegui/explore/timeseries.py), line 212 | The current explorer states that it requires Jupyter; browser support needs implementation. |
| Packaging | [pyproject.toml](../pyproject.toml) | Metadata, runtime dependencies, and dev tools use PEP 621 and uv. Python support is limited to 3.12 and 3.13. |
| Installation | [README.md](../README.md) | Documents uv development setup and standard downstream package installation. |
| CI | [main workflow](../.github/workflows/ci-main.yml) and [non-main workflow](../.github/workflows/ci-not-main.yaml) | Use locked uv installs on Python 3.12 and 3.13. |
| Docs | [ReadTheDocs configuration](../.readthedocs.yaml) | Uses uv sync with the docs extra and the repository lockfile. |

No tracked standalone launcher or Binder configuration was found.
This migration replaces duplicate dependency files with uv-managed project metadata.
The repository did not manage a conda environment.
Localization review
Data quality pillar review
ENSO methods (not urgent)
Knowledge transfer plan
DFU
Code review for Calvin
Analysis

The qualified released backend is
[`climakitae v1.6.0`](https://github.com/cal-adapt/climakitae/releases/tag/v1.6.0).
Its source contains `copy_query()` and `load_query()`, and its metadata permits Python 3.12 and newer.
Clean Linux environments installed and tested this release with Python 3.12 and 3.13.

Relevant backend sources:

- [Released ClimateData interface](https://github.com/cal-adapt/climakitae/blob/v1.6.0/climakitae/new_core/user_interface.py).
- [Released dataset factory](https://github.com/cal-adapt/climakitae/blob/v1.6.0/climakitae/new_core/dataset_factory.py).
- [Released package metadata](https://github.com/cal-adapt/climakitae/blob/v1.6.0/pyproject.toml).

## Qualification results

### Installation and dependency compatibility

Qualification used Linux x86_64 with Python 3.12.14 and 3.13.3.
Both environments imported `climakitae==1.6.0` from installed packages.
Both resolved `xclim==0.62.0`; `uv pip check` passed with 185 compatible packages.
The imports used `env -u PYTHONPATH` and `python -I` to exclude the local backend checkout.

The released backend requires `xclim>0.56.0` without an upper bound.
Import fails with `xclim==1.0.0` because `xclim.indices` is unavailable.
The GUI package must constrain `xclim` to `>0.56.0,<1.0`.
Only `xclim==0.62.0` was tested in both Python environments.

### Workflow and result checks

| Workflow | Live check | Result |
|---|---|---|
| WRF gridded data | UCLA, `t2max`, daily, d03 | Lazy `Dataset`; five simulations; units `K`; unadjusted models are filtered by default. |
| WRF monthly data | UCLA, `t2max`, 2001, d03, Sacramento County | Lazy `Dataset`; five simulations; `y=23`, `x=32`, `time=3`; units `K`. |
| LOCA2 future data | `ssp245`, 2040, d03, Sacramento County | Lazy `Dataset`; 33 simulations; `lat=24`, `lon=28`, `time=3`; units `K`. |
| LOCA2 historical data | `historical`, 2010, d03, Sacramento County | Lazy `Dataset`; 70 simulations; `lat=24`, `lon=28`, `time=3`; units `K`. |
| Mixed downscaling | Concurrent WRF and LOCA2 queries | Both returned separate `Dataset` objects. The GUI must place them in a named mapping. |
| Warming level | LOCA2, 1.5°C, 15-year window | Lazy `Dataset`; `sim=129`, `warming_level=1`, `time_delta=10950`. |
| Station correction | UCLA WRF `t2`, hourly, KSAC | Returned one station and 40,872 time steps. Data covered 2010-01-01 through 2014-08-31. |
| Hourly threshold input | UCLA WRF `t2`, SSP370, d01, Los Angeles County | Lazy `Dataset`; five simulations; `time=49`; unit conversion returned `degF`. |
| Unit conversion | WRF temperature data | The public `convert_units` processor returned `degC` and `degF` attributes. |

The old station path uses HadISD observations.
The released station processor uses HDP observations.
This is a scientific source change, not an equivalent replacement.
The station processor also drops leap days and warns when it converts `noleap` dates.
The station result uses Kelvin unless the GUI requests another supported unit.

Warming results use `time_delta`, not a standard `time` dimension.
The processor accepts `warming_level_months` and `add_dummy_time`.
The existing GUI uses a 5-to-25-year window; the live check used 15 years.
Use `add_dummy_time` only when a downstream helper requires a time coordinate.

The LOCA2 catalog returned 70 historical simulations and 33 SSP245 simulations.
Some SSP simulations have no matching historical record.
The backend warns and keeps SSP data when historical extension is not available.
Do not silently merge these results or claim equal model membership.
One all-model LOCA2 query timed out at 240 seconds.
The bounded three-day LOCA2 query returned 33 simulations in 20.04 seconds.
Treat large model and time selections as long-running jobs.

### Public options and state behavior

`DatasetFactory.get_catalog_options()` returned 28 variables.
`DatasetFactory.get_stations()` returned 33 stations, including KSAC.
`get_boundaries()` returned all current categories and names.
The lookup returned 58 counties, 483 cities, 140 watersheds, and 9,129 census tracts.
It also returned 11 states, 52 utilities, 28 forecast zones, 8 balancing areas, and 247 tribal areas.

Use `ClimateData.variable_id()`.
The released `variable()` method is deprecated.
Explicit `station_id()` and `network_id()` setters preserve their fields in `copy_query()`.
`load_query()` silently ignores those station fields.
`copy_query()` shallow-copies nested process values.
The GUI must validate keys and deep-copy each execution snapshot.

`get()` resets the query after execution and can return `None`.
A worker must use a separate execution instance.
The GUI must report `None` and empty results as failures, not successes.

`ClimateData` changes the package logger level and warning capture process-wide.
It also removes handlers from the `climakitae` logger.
Use one fixed service verbosity and do not send package logs to browser sessions.
The concurrent WRF and LOCA2 checks returned separate results with no observed cross-talk.

### Warming anomaly design

Use the 1850–1900 crossing table for all warming levels. An anomaly subtracts
the selected reference-window mean from each target window for the same
simulation. The reference choices are `historical (0.8 degC)` and
`present day (1.5 deg C)`. Keep targets below the reference and show negative
anomalies. Exclude only a target equal to the selected reference. Leave missing
reference data unavailable and show the affected simulations. A level label such
as `2.0°C` means warming above 1850–1900, not above the legacy 1981–2010 period.

LOCA2 warming calculations require an explicit runtime confirmation before retrieval.
The selection panel provides a checkbox, which starts unchecked.
Notebook callers can set `wl_params.loca2_runtime_acknowledged = True`.
Calculations can take much longer than three minutes; no three-minute application limit applies.

### Existing GUI helper classification

| GUI surface | Current dependency | v1.6.0 status and migration action |
|---|---|---|
| Selector and map | `DataParameters`, `_get_subarea`, `VariableDescriptions` | Replace with `ClimateData`, public option lookup, and `clip`. |
| Warming explorer | `DataInterface`, `load`, `climakitae.explore.warming` | Migrated retrieval and anomaly views to `ClimateData`. LOCA2 retrieval and adjusted WRF retrieval pass. WRF monthly anomalies also pass; long-running LOCA2 computation still needs end-to-end validation. |
| Threshold explorer | `get_threshold_data`, `threshold_tools` | Use `ClimateDataSelection.retrieve()` for named activity data; convert units and calculate counts in the GUI to preserve grouping, duration, and smoothing controls. |
| Time-series explorer | GUI-owned xarray transformations | Migrated. Accept an explicit Dataset variable or a DataArray. Retrieve GUI selections through `TimeSeries.from_selection()`. |
| Agnostic plots | Removed | The user removed this feature from the migration scope on November 17, 2026. No replacement is planned. |
| Core plotting helpers | `climakitae.util.colormap`, `reproject_data` | Available in v1.6.0; verify that retained calls do not use legacy retrieval. |

The released `Clip` processor supports named boundaries, points, bounding boxes,
station codes, census IDs, and shapefile paths.
Live clipping checks covered Sacramento County and KSAC.
Public option lookup passed for every current boundary category.
Add focused GUI tests for each established boundary mode during implementation.

### Preview budget

Use a bounded preview query, then select one explicit simulation and one time step.
Limit each preview computation to 30 seconds, 150,000 Dask graph tasks, and 1,000 output cells.
Run retrieval and preview work in a background worker.
Do not compute an ensemble mean over the full selection for a preview.

A WRF county query returned five simulations and a 23-by-32 grid.
The bounded query took 22.76 seconds.
One simulation and one time step produced 736 cells, with 335 finite cells.
The preview graph had 54,519 tasks and took 18.86 seconds to compute.
The repeat run took 24.97 seconds for the query and 15.80 seconds to compute.
A matching LOCA2 preview returned 672 cells and took 11.17 seconds to compute.
Its graph had 137,219 tasks, below the 150,000-task limit.
Both WRF runs and the LOCA2 run passed the 30-second compute budget.

For comparison, a five-simulation, seven-day WRF mean took 111.22 seconds to compute.
That reduction exceeds the preview time limit.
The GUI must state the selected simulation and time step before it computes a preview.

Run this command to repeat the WRF preview measurement:

```bash
env -u PYTHONPATH uv run --no-project --python 3.12 \
  --with "climakitae==1.6.0" --with "xclim==0.62.0" \
  python -I - <<'PY'
import time
import numpy as np
from climakitae.new_core.user_interface import ClimateData

started = time.perf_counter()
data = (
    ClimateData(verbosity=-1)
    .catalog("cadcat")
    .activity_id("WRF")
    .institution_id("UCLA")
    .table_id("day")
    .grid_label("d03")
    .variable_id("t2max")
    .processes({
        "clip": "Sacramento County",
        "time_slice": ("2001-01-01", "2001-01-03"),
        "convert_units": "degC",
    })
    .get()
)
query_seconds = time.perf_counter() - started
if data is None:
    raise RuntimeError("ClimateData returned None")

preview = data["t2max"].isel(sim=0, time=0)
task_count = len(preview.data.__dask_graph__())
started = time.perf_counter()
computed = preview.compute()
print({
    "query_seconds": query_seconds,
    "compute_seconds": time.perf_counter() - started,
    "graph_tasks": task_count,
    "cells": computed.size,
    "finite_cells": int(np.isfinite(computed.values).sum()),
})
PY
```

This budget covers the measured county previews, not every spatial selection.
Repeat the measurement for other preview modes before release.

## Design tree

```text
Established Panel GUI
|-- Every established workflow and plotting helper
|   |-- Notebook use
|   `-- Local browser and existing hosted Panel use
|-- GUI-only implementation
|   |-- Released backend and public interfaces
|   |-- No DataParameters or legacy retrieval, including indirect use
|   `-- Independent legacy analysis helpers permitted
|-- Persistent ClimateData query state per selected activity
|   |-- Minimal reactive/display state in GUI
|   |-- Deep snapshots and separate execution instances
|   `-- Revision-aware results and best-effort cancellation
|-- Dataset or named dataset mapping
|   |-- Explicit conversions and variable selection
|   `-- Lazy complete data; explicitly reduced previews
`-- One integrated major-release changeset
    |-- Documented Python interface and scientific-default changes
    |-- Linux Python 3.12 and 3.13
    `-- pyproject metadata, committed uv lock, and required release checks
```

See the approved [glossary](../GLOSSARY.md) for climate selection and preview terminology.
See the [state decision](adr/0001-persistent-selection-with-isolated-execution.md)
and [repository-scope decision](adr/0002-confine-backend-migration-to-gui.md).

## Implementation progress

- Complete: move package metadata, dependencies, CI, and documentation builds to pyproject and uv.
- Complete: add the ClimateData session adapter, isolated query snapshots, result validation, and bounded retrieval jobs.
- Decision: keep one authoritative ClimateData client per selected activity so combined WRF and LOCA2 queries remain separate.
- Complete: replace selector state and spatial controls with `ClimateDataSelection`; keep a separate session for each selected activity.
- Complete: migrate threshold retrieval and counts to the named `ClimateData` result contract. Mixed WRF and LOCA2 results display in separate tabs.
- Complete: migrate warming-level retrieval to the released processor. Compute reference-window anomalies by simulation and retain named WRF/LOCA2 results.
- Complete: migrate time-series transformations and plots without `climakitae.explore.timeseries`. Preserve simulation labels, seasonal controls, weighted monthly means, and resampled statistics.
- Complete: remove the agnostic module and the unused selector compatibility alias.
- Complete: audit the plotting helpers. `view()` accepts one `DataArray`; the README now selects the configured variable by activity and variable ID. The helper loads variable descriptions through the GUI metadata reader, not `climakitae.core.data_interface.VariableDescriptions`.
- Complete: warming postage stamps compute the lazy time-mean snapshots once before plotting. Before this change, `_unavailable_simulations()` failed on Dask arrays. Panel text now states the selected window length instead of a fixed 30 years.
- Complete: add `datashader` as a runtime dependency. The warming maps use `rasterize=True`, which requires it, and the old package metadata did not declare it.
- Complete: threshold plots accept the ClimateData `sim` dimension. Labels split into `simulation` (model and member) and `scenario` (SSP). Labels in another form plot as simulations without a scenario selector. Legacy `simulation` and `scenario` dimensions still plot.
- Complete: remove the TMY CDF helper and its test. Pre-computed climate profiles exist at `s3://cadcat/climate-profiles/` (TMY index: 525 files, 33 HadISD stations, four bias-adjusted WRF models, four GWL periods). A later feature can show them; climakitae 1.6.0 has no reader for this collection.
- Complete: add a core-view regression test for a `DataArray` with current spatial coordinates. Keep `view()` input as an explicit `DataArray`; do not select the first variable from a `Dataset`.
- Selector validation: `uv run --locked python -m pytest test/core/test_data_interface.py test/core/test_selection_translation.py test/core/test_climate_data.py -q` passed 35 tests.
- Current GUI validation before the time-series changes: `uv run --locked python -m pytest --no-header -q` passed 57 tests.
- Live selector initialization completed with the released backend. It exposed WRF and the default `t2` variable.
- The selector uses `all_touched=True` clipping and HDP station observations. These differ from the legacy selector and are documented in the README.
- A LOCA2 query for daily `tasmax`, ACCESS-CM2, 3 km Sacramento County data returned eight warming levels and nine simulations in about 35 seconds. A diagnostic command stopped its one-cell anomaly computation after 180 seconds. This does not establish a calculation failure. A separate one-cell slice still had 5,499,947 Dask tasks.
- WRF failure cause: default backend validation rejects explicitly requested CESM2 because it lacks a-priori bias adjustment. The filter remains enabled. The same daily UCLA/d01/Sacramento County warming query succeeded with adjusted EC-Earth3. Monthly EC-Earth3 anomalies at 2.0°C relative to 0.8°C computed in about 37 seconds, including retrieval. Seven clipped cells had finite anomalies.
- Second WRF failure cause: `_normalize_warming_datasets` treated one returned `xr.Dataset` as a mapping of activities, because `xr.Dataset` is a `Mapping`. Single-activity calculations failed with variable names as activity names. A regression test covers this case. After the fix, live monthly WRF EC-Earth3 anomalies at 2.0°C computed in 37 seconds, with seven finite cells.
- LOCA2 calculation now requires runtime confirmation, including mixed WRF/LOCA2 calculations. Offline tests verify rejection before retrieval, confirmation followed by successful calculation, and unchanged WRF behavior.
- Time-series live checks: monthly 2001 Sacramento County temperature data passed through `ClimateDataSelection` and `TimeSeries.from_selection()`. WRF EC-Earth3 returned one simulation and 12 time steps. LOCA2 ACCESS-CM2 returned three simulations and 12 time steps. A first-value computation and Panel creation passed for each.
- A separate LOCA2 monthly precipitation check failed in the released backend's unit-conversion processor: `ConvertUnits._convert_units.<locals>.<lambda>() got an unexpected keyword argument 'freq'`. The GUI time-series transform was not reached.
- Precipitation failure cause: the GUI requested a conversion from `kg m-2 s-1` to the same unit. In climakitae 1.6.0, the fallback converter for a same-unit flux request does not accept `freq`. A request for `mm` succeeded. The GUI now omits `convert_units` when the target unit equals the native unit. A regression test covers this case. Live monthly LOCA2 ACCESS-CM2 precipitation for 1981-2010, averaged over Sacramento County, then returned three simulations and 360 time steps through `TimeSeries.from_selection()` with a 12-month running mean. The backend defect remains upstream; no upstream code was changed.
- Single-activity threshold retrieval now distinguishes Dataset inputs from activity mappings. It had the same Dataset-as-Mapping defect as warming retrieval.
- [Reduced LOCA2 ensemble research](loca2-reduced-ensemble-guidance.md) distinguishes the Krantz skill evaluation from General Use Projections.
- Complete: LOCA2 uses only the five GUP model/member pairs. An empty model selection uses all five. A non-GUP model raises an error. The GUI filters exact members from the lazy result, because the backend has no member setter. A live monthly Sacramento County check returned five simulations with the published members.
- LOCA2 warming validation: monthly `tasmax` for Sacramento County at 3 km returned seven anomaly levels against the 0.8°C reference. The 1.5°C anomaly computed to finite values for all 13 available GUP model/member/SSP runs. `calculate()` took 15.7 seconds. The backend also warned about incomplete 0.8°C windows for excluded EC-Earth3 `r4i1p1f1` simulations before the GUI filtered those members.
- Follow-up: add an advanced option for more LOCA2 projections or the full ensemble.
- Time-series validation: `uv run --locked python -m pytest --no-header -q --disable-warnings` passed 74 tests. Black passed for all five changed Python files. Isort passed for the new time-series implementation and tests.
- Focused time-series tests passed 16 cases with 93% module coverage. The optional coverage plugin required preloading GUI dependencies because direct instrumented imports failed in NumPy/Dask and pyproj. No project dependency versions were changed.

Repeat the focused coverage check with:

```bash
uv run --locked --with pytest-cov python -c 'import climakitaegui.explore; import pytest; raise SystemExit(pytest.main(["test/explore/test_timeseries.py", "--cov=climakitaegui.explore.timeseries", "--cov-report=term-missing", "--no-header", "-q", "--disable-warnings"]))'
```

## State and execution

Put query translation and backend-specific behavior behind one GUI-owned module.
Use a small interface shared by the selector and explorers.
The backend adapter implements that interface; offline tests substitute controlled backend responses at the same seam.
Do not introduce a general plugin framework or duplicate adapters for each view.

The module hides option lookup, selection translation, execution snapshots, and result normalization.
It also hides backend-specific error handling.
Prefer extending existing GUI modules over creating a hierarchy of pass-through modules.

### Ownership

- Each GUI session owns one persistent `ClimateData` instance for each selected activity.
- Combined WRF and LOCA2 selections use separate query branches and return a named mapping.
- Decision (2026-11-17): the GUI does not offer the combined WRF and LOCA2 method. `_build_queries` rejects `"Dynamical+Statistical"`. The named-mapping result contract stays, but each selection now has one activity.
- Decision (2026-11-17): the WRF model list excludes `NON_WRF_BA_MODELS` (CESM2, CNRM-ESM2-1, FGOALS-g3). ERA5 stays for Historical Reconstruction. The backend unadjusted-model filter stays enabled.
- A small GUI layer owns widget notifications and display-only settings.
- Human-readable labels map to backend identifiers inside the GUI.
- Widget values reflect authoritative query state; they are not a second independently mutable query model.
- Each submitted operation receives a deep snapshot and a selection revision.
- Each worker uses a separate execution instance.
- Calling `get()` must never clear the persistent selection.

Use public structured option lookup, such as a qualified `DatasetFactory.get_catalog_options()` interface.
Do not access `ClimateData._factory`, mutate `_query`, or parse `show_*` output.
Do not assume `load_query()` accepts every field; verify explicit setters for every supported selection.
Reject unknown or unsupported fields instead of silently omitting them.

### Invalid choices and changed selections

When an upstream choice changes, recompute affected options.
Clear invalid dependent selections and explain the change.
Disable submission until all required selections are valid.
Do not silently substitute scenarios or variables.

When selections change, retain previous results with an explicit stale-result label.
Do not recompute automatically.
Require explicit reuse before analysis or export of stale data.
Keep that action distinct from retrieval for the current selection.
Discard completions whose selection revision no longer matches.

### Jobs and errors

Prevent duplicate active submissions within each session.
Keep the interface responsive while a worker retrieves or computes data.
Cancellation invalidates the operation and stops backend work where supported.
Do not claim that a canceled thread has stopped computing.
Keep resource accounting until backend work actually finishes; do not allow unbounded replacement workers.

Handle exceptions, `None`, and empty or unsupported results explicitly.
Display an operation-scoped failure, not an empty success.
Do not invent backend diagnostic detail when the backend returns only `None`.
Do not stream package-global logs into individual browser sessions.

Qualify shared backend catalog and logging behavior before using concurrent sessions.
Separate query instances alone do not prove session isolation.
If GUI-owned isolation cannot satisfy the contract, block release.

## Result contract

Successful retrieval returns one of:

- A lazy `xarray.Dataset`.
- A named mapping from result keys to lazy `xarray.Dataset` objects.

Convert a `DataArray` explicitly while preserving its name and metadata.
If a variable name is missing or ambiguous, require an explicit resolution.
Validate every member of a result mapping.
Never silently choose its first entry, merge incompatible entries, or discard variables.
Plots select their required variable and result key explicitly.

Keep complete retrieved data lazy.
Compute only bounded previews or requested analysis and output operations.
The GUI must state preview reductions before computation.
A preview must not replace the complete retrieved climate data.

The preview budget is deliberately deferred to backend qualification.
Record numeric limits, representative inputs, and a repeatable measurement command before release.
Cover spatial extent, time range, and ensemble size when estimating work.
Do not use the final displayed array size as a proxy for computation cost.

## Workflow coverage

| Established surface | Required work |
|---|---|
| Main `Select` interface | Replace inheritance, parameter bindings, map helpers, and retrieval. Document the replacement Python interface. |
| Scenario timeline and map | Preserve their scientific meaning while using the new selection state and public metadata. |
| Warming explorer | Migrate selection and retrieval, warming snapshots, and existing IPCC plots. |
| Threshold explorer | Migrate retrieval and controls; retain only independent computation helpers. |
| Time-series explorer | Migrate dependent state and support browser use as well as notebooks. |
| Core data views | Select variables explicitly and preserve supported plot return behavior unless a break is documented. |
| Threshold plotting tools | Verify result dimensions, metadata, units, and geographic handling. |
| Agnostic plotting helpers | Verify warming-level/time conversion and WRF/LOCA plots against the new results. |
| TMY CDF plotting | Removed. Pre-computed climate profiles are a later feature; profile computation belongs to a separate tool. |

Qualification must enumerate every actual retrieval branch before implementation.
Qualify programmatic station and coordinate queries separately from the visible GUI.
Follow dependencies through inherited analysis classes as well as imports.
An apparently independent legacy helper fails this policy if it reaches legacy retrieval at runtime.

Record differences from old defaults with the affected selections and observed consequences.
Scientific acceptance means agreement with the qualified `ClimateData` behavior, not legacy-result equality.
Do not treat changed units, model membership, dimensions, or temporal coverage as incidental plotting differences.

## Notebook and browser integration

### Notebook feedback decision: November 26, 2026

The default selection view uses warming levels and starts at 0.8 degrees C.
An **Advanced options** switch exposes the time-based approach and its controls.
Closing advanced options returns the selection to the warming-level approach.

Neither view offers stations, coordinate boxes, or warming-window controls.
Programmatic station and coordinate queries remain available through `ClimateDataSelection`.
The warming-window parameter remains available programmatically.
Location entry searches known boundary names and supports one or multiple counties.
Clearing the location selection must not silently select a different county.

The notebook uses `pn.extension(comms="ipywidgets")`.
The package includes `jupyter-bokeh` so VS Code can send control changes to the kernel.
The earlier HTML output displayed controls without the required widget communication channel.

Local validation passed 94 offline tests.
Browser checks confirmed that county search, multiple counties, grid changes, and advanced controls reach Python.
The selector module measured 85% coverage.
The updated JupyterHub notebook still requires live validation.

### Shared integration requirements

Build shared Panel views rather than separate notebook and browser implementations.
Add a documented standalone entry point for local use and existing hosted Panel servers.
Use a factory that creates independent views, query state, and job state for each browser session.

Run blocking retrieval outside the UI callback.
Apply UI updates through supported Panel/Bokeh scheduling.
Test cleanup after session destruction and cancellation.
Do not expose an unauthenticated public deployment as an implied supported hosting setup.

All established workflows must work in both interfaces.
Returning a Panel object or opening a browser page alone does not satisfy this requirement.
Tests must operate controls and verify displayed results or explicit failures.

## Backend qualification

Before implementing the refactor, verify:

1. A released distribution installs on Linux with Python 3.12 and 3.13.
2. Its public interfaces support every established selection and required option lookup.
3. Explicit setters preserve every submitted field, including station-related fields where required.
4. Actual result types and dimensions fit the approved result contract.
5. Backend defaults and relevant differences from legacy behavior are recorded.
6. GUI-owned execution can provide session isolation despite shared backend state.
7. Small live retrieval fixtures cover every supported retrieval path.
8. A measured preview budget has a repeatable test.

If qualification fails, record the missing capability and stop the release.
Do not add a private-interface workaround or silently remove an established workflow.
Reopen the design with the user if the approved constraints cannot all be met.

## Packaging

Make `pyproject.toml` the source for metadata and dependency declarations.
Keep runtime requirements separate from development and documentation requirements.
Commit a generated `uv.lock`; never edit it manually.
Use locked uv installation in development verification, CI, and documentation builds.

Use the qualified released backend requirement.
The lock records exact project versions; downstream package consumers resolve the published package requirements independently.
Do not require the repository lockfile for ordinary wheel installation.
Do not claim reproducibility from an unlocked install.

Check consumers before removing `setup.py`, `setup.cfg`, or requirements files.
Move relevant test and formatting configuration rather than dropping it.
Update both CI workflows and ReadTheDocs installation.
Change existing dependency limits only where required for the approved Python matrix or workflow compatibility.

Verify wheels and source distributions include required modules and resources.
Check the full package tree rather than only the package root import.
Run installation checks without conda or a preexisting project environment.
Record exact successful commands; do not publish planning examples as executed evidence.

### Packaging verification

The package now uses the released `climakitae==1.6.0` dependency.
It constrains `xclim` to `>0.56.0,<1.0`, as required by the qualification result.
The `pyproject.toml` Python range matches the approved 3.12 and 3.13 matrix.
The `docs` extra preserves the existing downstream extra while ReadTheDocs uses uv.
`MANIFEST.in` excludes the untracked prototype tests and application from distributions.

All commands below ran on Linux x86_64 with uv 0.8.18.
Clean locked installs passed with Python 3.12.14 and 3.13.3.
Both wheel and source-distribution builds passed on both versions.
Fresh downstream wheel installs passed without `uv.lock`; `uv pip check` passed.
The Sphinx build passed with the locked documentation extra.

```console
uv lock --python 3.12
uv lock --check
UV_PROJECT_ENVIRONMENT=/tmp/climakitaegui-312.uLS4Fe uv sync --locked --python 3.12
UV_PROJECT_ENVIRONMENT=/tmp/climakitaegui-313.lxYZ8h uv sync --locked --python 3.13
uv build --python 3.12 --out-dir /tmp/climakitaegui-312.uLS4Fe/dist
uv build --python 3.13 --out-dir /tmp/climakitaegui-313.lxYZ8h/dist
uv venv --python 3.12 /tmp/climakitaegui-wheel-312.8EHL1c
uv pip install --python /tmp/climakitaegui-wheel-312.8EHL1c/bin/python /tmp/climakitaegui-312.uLS4Fe/dist/climakitaegui-1.3.0-py3-none-any.whl
uv pip check --python /tmp/climakitaegui-wheel-312.8EHL1c/bin/python
uv venv --python 3.13 /tmp/climakitaegui-wheel-313.bh5IDr
uv pip install --python /tmp/climakitaegui-wheel-313.bh5IDr/bin/python /tmp/climakitaegui-313.lxYZ8h/dist/climakitaegui-1.3.0-py3-none-any.whl
uv pip check --python /tmp/climakitaegui-wheel-313.bh5IDr/bin/python
UV_PROJECT_ENVIRONMENT=/tmp/climakitaegui-312.uLS4Fe uv sync --locked --extra docs --python 3.12
UV_PROJECT_ENVIRONMENT=/tmp/climakitaegui-312.uLS4Fe uv run --locked --extra docs --python 3.12 sphinx-build -b html docs /tmp/climakitaegui-312.uLS4Fe/docs-build
```

An earlier cross-version check did not collect the tracked GUI tests.
The released backend no longer provides `climakitae.explore.thresholds`.
The threshold migration replaced this import, and the current tracked test suite passes.
The locked Black check also found pre-existing formatting in
`test/core/test_data_interface.py` and the untracked `prototype_app.py`.
No unrelated formatting changes were made.

## Work items and dependencies

All tasks have priority P2.
They belong to one integrated changeset, not separate public migration stages.
Task ordering describes prerequisites, not authorization to start implementation.

| Beads ID | Work item | Prerequisite |
|---|---|---|
| `climakitae-d91.5.1` | Qualify released backend and preview budget | None |
| `climakitae-d91.5.2` | Migrate packaging and build consumers | `.1` |
| `climakitae-d91.5.3` | Implement persistent state and backend adapter | `.2` |
| `climakitae-d91.5.4` | Migrate selector and spatial controls | `.3` |
| `climakitae-d91.5.5` | Migrate explorers and plotting helpers | `.4` |
| `climakitae-d91.5.6` | Integrate notebook and browser workflows | `.4`, `.5` |
| `climakitae-d91.5.7` | Validate integrated release and update user documentation | `.6` |

```mermaid
flowchart LR
    Q[".1 Qualify"] --> P[".2 Packaging"]
    P --> S[".3 State and adapter"]
    S --> C[".4 Selector"]
    C --> E[".5 Explorers and plots"]
    C --> B[".6 Notebook and browser"]
    E --> B
    B --> V[".7 Release validation"]
```

The epic is related to existing migration infrastructure task `climakitae-d91.1`.
It does not depend on completing unrelated upstream migration work.

## Release acceptance

- Fresh locked installations pass on Linux Python 3.12 and 3.13.
- Wheel and source distribution build and install checks pass.
- Offline tests cover state reset, nested snapshot independence, and option invalidation.
- Result tests cover datasets, arrays, named mappings, and explicit failures.
- A deterministic delayed-worker test proves UI responsiveness before worker completion.
- Concurrent-session tests show no selection, result, cancellation, or diagnostic leakage.
- Canceled or outdated jobs cannot replace current results.
- Preview measurements satisfy the numeric budget recorded during qualification.
- Every established workflow works in both a notebook and a browser session.
- Required small live-data release checks pass for every supported retrieval path.
- Runtime dependency checks find no supported path through `DataParameters` or legacy retrieval.
- Documentation lists public interface breaks and actual scientific-default changes.
- Installation documentation and automation do not require conda.
- The previous stable release remains available as the rollback artifact.

Use focused outcome tests and mock external access during normal development.
Do not mock internal methods merely to preserve old implementation tests.
The existing tracked tests live under [test/](../test/); the untracked [tests/](../tests/) directory contains prototype material.
Choose test discovery explicitly and preserve unrelated files.
Use the repository's required test-development workflow when implementation begins.

Live checks are release requirements, not mandatory checks for every normal CI run.
Record each command, environment, and result in release evidence.
Any required failure blocks release.

## Initial design-stage verification

- Inspected established GUI surfaces and their legacy dependencies.
- Queried existing architecture graphs and verified relevant source behavior.
- Inspected released backend source and Python metadata for `v1.6.0`.
- Checked existing Beads work before creating the GUI epic.
- Validated the eight new Beads records with `bd lint`.
- Checked task dependencies with `bd dep cycles`.

The Beads records were read back from the persistent database.
Beads reported an automatic Git staging failure.
The records remain saved; no Git staging repair or commit was attempted.

The initial design stage did not run application tests, package builds, or live queries.
Backend qualification and packaging validation ran later; their results appear above.
No GUI application implementation or Git commit has been made.

## Documentation sources

- [uv project layout and lockfile](https://docs.astral.sh/uv/concepts/projects/layout/).
- [uv GitHub Actions integration](https://docs.astral.sh/uv/guides/integration/github/).
- [Panel session factories](https://panel.holoviz.org/how_to/server/multiple.html).
- [Panel asynchronous callbacks](https://panel.holoviz.org/how_to/callbacks/async.html).
- [Panel safe server callbacks](https://panel.holoviz.org/how_to/callbacks/server.html).

Upstream uv and Panel guidance was checked through Context7.
Verify guidance against the selected dependency versions during implementation.
