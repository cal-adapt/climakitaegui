"""Tests for ClimateData time-series inputs and GUI-owned transformations."""

import datetime as dt

import dask.array as da
import numpy as np
import pandas as pd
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


