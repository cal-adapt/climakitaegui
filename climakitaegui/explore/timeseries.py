"""Explore time-series transformations without legacy backend retrieval."""

import datetime as dt

import hvplot.xarray
import panel as pn
import param
import xarray as xr

from climakitaegui.core.data_interface import ClimateDataSelection


class TimeSeriesParameters(param.Parameterized):
    """Keep transformations for one explicitly selected time-series variable.

    Parameters
    ----------
    dataset : xarray.DataArray or xarray.Dataset
        Time-series data. Spatial averages or individual cells are required.
    variable : str, optional
        Required variable name when the input is a Dataset.
    **params
        Initial transformation settings.
    """

    anomaly = param.Boolean(default=True, label="Difference from a historical mean")
    reference_range = param.CalendarDateRange(
        default=(dt.date(1981, 1, 1), dt.date(2010, 12, 31))
    )
    remove_seasonal_cycle = param.Boolean(default=False)
    separate_seasons = param.Boolean(
        default=False, label="Disaggregate into four seasons"
    )
    smoothing = param.Selector(default="None", objects=["None", "Running Mean"])
    num_timesteps = param.Integer(default=0, bounds=(0, 240))
    extremes = param.ListSelector(
        default=[], objects=["Min", "Max", "Percentile"], check_on_set=True
    )
    resample_window = param.Integer(default=1, bounds=(1, 30))
    resample_period = param.Selector(
        default="years", objects=["hours", "days", "months", "years"]
    )
    percentile = param.Number(default=0, bounds=(0, 1), step=0.01)
    _time_scales = {"hours": "h", "days": "D", "months": "MS", "years": "YS-SEP"}

    def __init__(
        self,
        dataset: xr.DataArray | xr.Dataset,
        *,
        variable: str | None = None,
        **params,
    ) -> None:
        """Validate one variable and preserve simulation and scenario dimensions."""
        if isinstance(dataset, xr.Dataset):
            if variable is None:
                raise ValueError("Select a variable explicitly for a Dataset input.")
            if variable not in dataset.data_vars:
                raise KeyError(
                    f"Dataset does not contain selected variable {variable!r}."
                )
            data = dataset[variable]
        elif isinstance(dataset, xr.DataArray):
            data = dataset
            if variable is not None and variable != data.name:
                raise ValueError("The selected variable does not match the DataArray.")
        else:
            raise TypeError("Pass an xarray Dataset or DataArray.")
        if "time" not in data.dims or data.sizes["time"] == 0:
            raise ValueError("Time-series data must have a nonempty time dimension.")
        if not (
            data.time.to_index().is_monotonic_increasing
            and data.time.to_index().is_unique
        ):
            raise ValueError("Time values must be unique and increasing.")
        if not hasattr(data.time, "dt"):
            raise ValueError("Time values must be calendar dates.")
        spatial_dims = set(data.dims) & {"x", "y", "lat", "lon"}
        if any(data.sizes[dim] > 1 for dim in spatial_dims):
            raise ValueError(
                "Select one grid cell or calculate a spatial average first."
            )
        self.data = data.squeeze(dim=sorted(spatial_dims), drop=True)
        frequency = data.attrs.get("frequency", data.attrs.get("table_id"))
        self._monthly = frequency in {"monthly", "1month", "mon"}
        if frequency is None and data.sizes["time"] >= 3:
            inferred = xr.infer_freq(data.time)
            self._monthly = inferred is not None and inferred.startswith(("MS", "ME"))
        super().__init__(**params)
        if self._monthly:
            self.param.resample_period.objects = ["months", "years"]
        elif frequency in {"daily", "day"}:
            self.param.resample_period.objects = ["days", "months", "years"]
        if self.resample_period not in self.param.resample_period.objects:
            raise ValueError("The resample period is shorter than the input time step.")
        if self.remove_seasonal_cycle:
            self.anomaly = True

    @param.depends("anomaly", watch=True)
    def _update_seasonal_cycle(self) -> None:
        """Disable seasonal-cycle removal when anomalies are disabled."""
        if not self.anomaly:
            self.remove_seasonal_cycle = False

    @param.depends("remove_seasonal_cycle", watch=True)
    def _update_anomaly(self) -> None:
        """Enable anomalies when seasonal-cycle removal is selected."""
        if self.remove_seasonal_cycle:
            self.anomaly = True

    def _anomaly(self, data: xr.DataArray) -> xr.DataArray:
        """Subtract each simulation's reference mean without filling missing data."""
        start, end = self.reference_range
        if start > end:
            raise ValueError("The reference range must start before it ends.")
        reference = data.sel(time=slice(str(start), str(end)))
        if reference.sizes["time"] == 0:
            raise ValueError("The reference range does not overlap the input data.")
        if self._monthly:
            mean = reference.weighted(reference.time.dt.days_in_month).mean("time")
        else:
            mean = reference.mean("time")
        return data - mean

    def _running_mean(self, data: xr.DataArray) -> xr.DataArray:
        """Apply a centered mean, weighted by days for monthly input."""
        if self._monthly:
            values = data.rolling(time=self.num_timesteps, center=True).construct(
                "window"
            )
            weights = (
                data.time.dt.days_in_month.rolling(time=self.num_timesteps, center=True)
                .construct("window")
                .fillna(0)
            )
            return values.weighted(weights).mean("window", skipna=False)
        return data.rolling(time=self.num_timesteps, center=True).mean()

    def _extremes(self, data: xr.DataArray) -> xr.DataArray:
        """Calculate selected resampled statistics without reducing simulations."""
        frequency = f"{self.resample_window}{self._time_scales[self.resample_period]}"
        grouped = data.resample(time=frequency)
        results = []
        labels = []
        for statistic in self.extremes:
            if statistic == "Min":
                result = grouped.min("time")
            elif statistic == "Max":
                result = grouped.max("time")
            else:
                result = grouped.quantile(self.percentile, dim="time").drop_vars(
                    "quantile"
                )
            results.append(result)
            labels.append(statistic)
        return xr.concat(results, dim=xr.IndexVariable("extremes", labels))

    def transform_data(self) -> xr.DataArray:
        """Return lazy transformations while retaining every simulation.

        Returns
        -------
        xarray.DataArray
            Transformed data with input units and transformation metadata.
        """
        data = self.data
        if self.remove_seasonal_cycle:
            data = data.groupby("time.month") - data.groupby("time.month").mean("time")
        if self.anomaly:
            data = (
                data.groupby("time.season").map(self._anomaly)
                if self.separate_seasons
                else self._anomaly(data)
            )
        if self.smoothing == "Running Mean" and self.num_timesteps > 0:
            data = (
                data.groupby("time.season").map(self._running_mean)
                if self.separate_seasons
                else self._running_mean(data)
            )
        if self.extremes:
            if self.separate_seasons:
                data = xr.concat(
                    [
                        self._extremes(season_data)
                        for _, season_data in data.groupby("time.season")
                    ],
                    dim=xr.IndexVariable(
                        "season", [season for season, _ in data.groupby("time.season")]
                    ),
                    join="outer",
                )
            else:
                data = self._extremes(data)
        data = data.copy(deep=False)
        data.attrs = dict(self.data.attrs)
        for name in (
            "anomaly",
            "reference_range",
            "remove_seasonal_cycle",
            "separate_seasons",
            "smoothing",
            "num_timesteps",
            "extremes",
            "resample_window",
            "resample_period",
            "percentile",
        ):
            data.attrs[f"timeseries: {name}"] = str(getattr(self, name))
        return data

    @param.depends(
        "anomaly",
        "reference_range",
        "separate_seasons",
        "smoothing",
        "num_timesteps",
        "remove_seasonal_cycle",
        "extremes",
        "resample_window",
        "resample_period",
        "percentile",
    )
    def view(self):
        """Plot simulation lines with controls for remaining labeled dimensions."""
        data = self.transform_data()
        if data.name is None:
            data = data.rename("value")
        by = [dim for dim in ("sim", "simulation", "extremes") if dim in data.dims]
        groupby = [dim for dim in data.dims if dim not in {"time", *by}]
        if self.separate_seasons and "season" not in groupby:
            groupby.append("time.season")
        title = "Difference from reference mean" if self.anomaly else "Time series"
        return data.hvplot.line(
            x="time",
            by=by,
            groupby=groupby,
            widget_location="bottom",
            title=title,
        )


def timeseries_visualize(choices: TimeSeriesParameters) -> pn.Card:
    """Display transformation controls and their current time-series plot.

    Parameters
    ----------
    choices : TimeSeriesParameters
        Input variable and current transformation settings.

    Returns
    -------
    panel.Card
        Controls and an interactive plot of the transformed series.
    """
    return pn.Card(
        pn.Row(
            pn.Param(
                choices,
                parameters=[
                    "anomaly",
                    "reference_range",
                    "remove_seasonal_cycle",
                    "separate_seasons",
                    "smoothing",
                    "num_timesteps",
                ],
                show_name=False,
            ),
            pn.Param(
                choices,
                parameters=[
                    "extremes",
                    "percentile",
                    "resample_window",
                    "resample_period",
                ],
                show_name=False,
            ),
        ),
        pn.pane.Markdown(
            "Smoothing uses a centered running mean. "
            "Monthly means use the number of days in each month as weights. "
            "Yearly resampling starts in September."
        ),
        choices.view,
        title="Timeseries Explorer",
        collapsible=False,
    )


class TimeSeries:
    """Explore a DataArray or one explicit variable from a ClimateData Dataset.

    Parameters
    ----------
    data : xarray.DataArray or xarray.Dataset
        Spatially averaged data or a selected grid cell, with a time dimension.
    variable : str, optional
        Required variable name for Dataset input.
    **params
        Initial settings for TimeSeriesParameters.
    """

    def __init__(
        self,
        data: xr.DataArray | xr.Dataset,
        *,
        variable: str | None = None,
        **params,
    ) -> None:
        """Create time-series controls without retrieving or computing data."""
        self.choices = TimeSeriesParameters(data, variable=variable, **params)

    @classmethod
    def from_selection(cls, selection: ClimateDataSelection, **params) -> "TimeSeries":
        """Retrieve one GUI selection through its persistent ClimateData adapter.

        Parameters
        ----------
        selection : ClimateDataSelection
            Configured single-activity selection, with one cell or area averaging.
        **params
            Initial transformation settings.

        Returns
        -------
        TimeSeries
            Explorer for the selected variable. Retrieval is synchronous.
        """
        if len(selection.variable_ids_by_activity) != 1:
            raise ValueError("Select exactly one activity and variable.")
        variable = next(iter(selection.variable_ids_by_activity.values()))
        return cls(selection.retrieve(), variable=variable, **params)

    def explore(self) -> pn.Card:
        """Return the shared Panel controls for notebook or browser display."""
        return timeseries_visualize(self.choices)

    def output_current(self) -> xr.DataArray:
        """Return the current lazy transformation with its settings as metadata."""
        return self.choices.transform_data()
