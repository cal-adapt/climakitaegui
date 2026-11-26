# Migration to ClimateData

The GUI no longer uses the legacy `DataParameters` interface.
New selections use `ClimateData` through `ClimateDataSelection`.

## Main changes

- Select WRF or LOCA2, but not both in one query.
- Select the variable ID for the chosen activity.
- Use only bias-corrected WRF models in the GUI.
- Use the five GUP models as the LOCA2 default.
- Confirm the long runtime before the GUI retrieves LOCA2 anomalies.
- Pass a `DataArray` to the plotting helper.

The GUI removed the agnostic selection mode.
It also removed computed TMY workflows.

## Update code that reads variables

Do not select the first variable from a dataset.
Map the selected downscaling method to its activity ID, then read the variable ID:

```python
activity_id = selection.downscaling_method_to_activity_id[
    selection.downscaling_method
]
variable_id = selection.variable_ids_by_activity[activity_id]
data = dataset[variable_id]
```

Pass the resulting `DataArray` to the plot helper:

```python
import climakitaegui as ckg

ckg.view(data)
```

See [Get started](getting-started.md) for a complete notebook example.
