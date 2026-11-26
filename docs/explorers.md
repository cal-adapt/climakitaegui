# Explorer tools

The explorer tools use `ClimateData` for data access.
They accept explicit selections and return notebook-ready plots.

## Warming levels

The warming explorer supports absolute warming levels and anomaly views.
The historical baseline is 0.8 °C above the 1850–1900 baseline.
The current baseline is 1.2 °C above the same reference.
The present-day label uses 1.5 °C for 2026.

The anomaly view uses the selected reference level.
It can show negative anomalies when the requested period is cooler.
Warming plots compute lazy snapshots before they render.

LOCA2 anomaly retrieval can take a long time.
The user must confirm this cost before the GUI starts the query.
WRF and LOCA2 cannot be selected in the same query.
The WRF selector includes only bias-corrected models.

## Thresholds

Threshold plots use the current `ClimateData` simulation dimension.
The plot helper supports a `DataArray` or a selected simulation.
Select the required variable before you pass data to the plot helper.

## Time series

Create a time series from a data selection:

```python
from climakitaegui.explore.timeseries import TimeSeries

series = TimeSeries.from_selection(selection)
series.explore()
```

For notebook work, keep the requested area and time range small.
The retrieval and plot updates can otherwise take time.

## Typical Meteorological Years

The GUI no longer computes new Typical Meteorological Years.
The pre-computed profile viewer is not part of this migration.
A separate profile-computation tool is out of scope for this package.

## LOCA2 projection selection

LOCA2 uses the five General Use Projections (GUPs) by default.
The current selector does not offer a full-ensemble option.
Read the [projection guidance](loca2-reduced-ensemble-guidance.md) before you interpret a reduced ensemble.
