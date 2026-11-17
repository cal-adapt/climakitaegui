"""Tests for ClimateData time-series inputs and GUI-owned transformations."""

import datetime as dt

import dask.array as da
import numpy as np
import pandas as pd
import panel as pn
import pytest
import xarray as xr

from climakitaegui.explore.timeseries import TimeSeries


def _series():
    """Return two lazy simulation series with labeled monthly time values."""
    return xr.DataArray(
        da.from_array([[1.0, 3.0, 5.0], [11.0, 13.0, 15.0]], chunks=(1, 2)),
        dims=("sim", "time"),
        coords={
            "sim": ["WRF_model_a", "WRF_model_b"],
            "time": pd.date_range("2001-01-01", periods=3, freq="MS"),
        },
        name="t2",
        attrs={"units": "K", "frequency": "mon"},
    )


class TestTimeSeriesInputs:
    """Test explicit ClimateData variable selection without legacy retrieval."""

    def test_dataset_requires_explicit_variable_and_keeps_simulations(self):
        """Do not select the first variable or reduce the simulation dimension."""
        data = _series()
        dataset = xr.Dataset({"other": data + 100, "t2": data})
        with pytest.raises(ValueError, match="variable explicitly"):
            TimeSeries(dataset)
        with pytest.raises(KeyError, match="selected variable 'missing'"):
            TimeSeries(dataset, variable="missing")

        explorer = TimeSeries(dataset, variable="t2", anomaly=False)
        result = explorer.output_current()

        assert isinstance(result.data, da.Array)
        xr.testing.assert_equal(result, data)
        assert result.attrs["units"] == "K"
        assert result.attrs["timeseries: anomaly"] == "False"
        assert "timeseries: anomaly" not in data.attrs

    @pytest.mark.parametrize(
        ("data", "message"),
        [
            (_series().expand_dims(x=[0, 1]), "one grid cell"),
            (_series().isel(time=slice(0, 0)), "nonempty time"),
            (_series().isel(time=[1, 0, 2]), "unique and increasing"),
            (_series().assign_coords(time=[1, 2, 3]), "calendar dates"),
        ],
    )
    def test_invalid_inputs_fail_explicitly(self, data, message):
        """Reject ambiguous spatial reductions and invalid time coordinates."""
        with pytest.raises(ValueError, match=message):
            TimeSeries(data)

    def test_from_selection_uses_selected_variable_through_adapter(self):
        """Use the GUI retrieval contract without changing the saved selection."""

        class Selection:
            """Provide one already configured ClimateData selection."""

            variable_ids_by_activity = {"WRF": "t2"}

            def retrieve(self):
                """Return the adapter's Dataset result without computing it."""
                return xr.Dataset({"other": _series() + 100, "t2": _series()})

        selection = Selection()
        explorer = TimeSeries.from_selection(selection, anomaly=False)
        xr.testing.assert_equal(explorer.output_current(), _series())
        assert selection.variable_ids_by_activity == {"WRF": "t2"}


class TestTimeSeriesTransforms:
    """Test scientific transformations while retaining labeled simulations."""

    def test_monthly_anomalies_weight_reference_and_keep_missing_simulation(self):
        """Weight monthly means by days and never fill a missing reference."""
        data = _series().where(_series().sim != "WRF_model_b")
        explorer = TimeSeries(
            data,
            reference_range=(dt.date(2001, 1, 1), dt.date(2001, 2, 28)),
        )
        result = explorer.output_current().compute()
        expected = np.array([1.0, 3.0, 5.0]) - (31 + 3 * 28) / 59

        np.testing.assert_allclose(result.sel(sim="WRF_model_a"), expected)
        assert result.sel(sim="WRF_model_b").isnull().all()
        explorer.choices.reference_range = (
            dt.date(1981, 1, 1),
            dt.date(1982, 1, 1),
        )
        with pytest.raises(ValueError, match="does not overlap"):
            explorer.output_current()

    @pytest.mark.parametrize("monthly", [True, False])
    def test_running_mean_uses_month_weights_only_for_monthly_data(self, monthly):
        """Keep centered-window edges missing and use the correct time weights."""
        dates = pd.date_range("2001-01-01", periods=3, freq="MS" if monthly else "D")
        data = xr.DataArray(
            da.from_array([1.0, 9.0, 5.0], chunks=2),
            dims="time",
            coords={"time": dates},
            attrs={"frequency": "mon" if monthly else "day"},
        )
        explorer = TimeSeries(
            data, anomaly=False, smoothing="Running Mean", num_timesteps=3
        )
        result = explorer.output_current().compute()

        assert np.isnan(result.isel(time=[0, 2])).all()
        assert result.isel(time=1).item() == pytest.approx(
            (31 + 9 * 28 + 5 * 31) / 90 if monthly else 5
        )

    @pytest.mark.parametrize("separate_seasons", [False, True])
    def test_extremes_keep_simulations_and_separate_seasons(self, separate_seasons):
        """Calculate min, max, and percentiles without mixing simulation values."""
        data = _series()
        explorer = TimeSeries(
            data,
            anomaly=False,
            extremes=["Min", "Max", "Percentile"],
            percentile=0.5,
            separate_seasons=separate_seasons,
        )
        result = explorer.output_current().compute()
        assert result.sizes["sim"] == 2
        if separate_seasons:
            assert set(result.season.values) == {"DJF", "MAM"}
            result = result.sel(season="DJF")
            expected = [1.0, 3.0, 2.0]
        else:
            expected = [1.0, 5.0, 3.0]
        np.testing.assert_allclose(
            result.sel(sim="WRF_model_a").squeeze(), expected
        )
        np.testing.assert_allclose(
            result.sel(sim="WRF_model_b").squeeze(), np.array(expected) + 10
        )

    def test_seasonal_transforms_keep_time_order_and_input_unchanged(self):
        """Remove a repeating monthly cycle and smooth each season independently."""
        dates = xr.date_range(
            "2001-01-01", periods=24, freq="MS", calendar="noleap", use_cftime=True
        )
        values = np.tile(np.arange(12.0), 2)
        data = xr.DataArray(
            da.from_array(values, chunks=6),
            dims="time",
            coords={"time": dates},
            attrs={"frequency": "mon"},
        )
        explorer = TimeSeries(
            data,
            remove_seasonal_cycle=True,
            separate_seasons=True,
            smoothing="Running Mean",
            num_timesteps=3,
        )
        result = explorer.output_current().compute()

        assert result.time.to_index().equals(data.time.to_index())
        np.testing.assert_allclose(result.dropna("time"), 0)
        np.testing.assert_allclose(data.compute(), values)
        explorer.choices.anomaly = False
        assert not explorer.choices.remove_seasonal_cycle
        explorer.choices.remove_seasonal_cycle = True
        assert explorer.choices.anomaly


class TestTimeSeriesPanel:
    """Test plots for both ClimateData and previously labeled time series."""

    @pytest.mark.parametrize("legacy_dimensions", [False, True])
    @pytest.mark.parametrize("seasonal_extremes", [False, True])
    def test_panel_renders_without_assuming_scenario_or_simulation_dimensions(
        self, legacy_dimensions, seasonal_extremes
    ):
        """Render every simulation without requiring legacy scenario labels."""
        data = _series()
        if legacy_dimensions:
            data = data.rename(sim="simulation").expand_dims(
                scenario=["Historical + SSP 3-7.0"]
            )
        explorer = TimeSeries(
            data,
            anomaly=False,
            separate_seasons=True,
            extremes=["Max"] if seasonal_extremes else [],
        )
        panel = explorer.explore()

        assert isinstance(panel, pn.Card)
        assert panel.get_root() is not None
        simulation_dim = "simulation" if legacy_dimensions else "sim"
        assert explorer.output_current().sizes[simulation_dim] == 2


