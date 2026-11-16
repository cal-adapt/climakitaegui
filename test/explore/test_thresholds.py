"""Tests for the ClimateData-backed threshold panel."""

import importlib

import numpy as np
import pandas as pd
import pytest
import param
import xarray as xr

from climakitae.core.constants import UNSET
from climakitaegui.explore.thresholds import (
    _convert_threshold_units,
    _retrieve_threshold_data,
    ThresholdParameters,
)
from climakitaegui.explore.threshold_tools import plot_exceedance_count


class _FakeSelection:
    """Return named datasets for the selected activity IDs."""

    variable_ids_by_activity = {"WRF": "t2", "LOCA2": "tas"}
    units = "degC"

    def retrieve(self):
        """Return one dataset per activity with a non-selected variable first."""
        return {
            "WRF": xr.Dataset(
                {
                    "other": ("time", [1.0]),
                    "t2": xr.DataArray([273.15], dims="time", attrs={"units": "K"}),
                }
            ),
            "LOCA2": xr.Dataset(
                {
                    "other": ("time", [2.0]),
                    "tas": xr.DataArray([283.15], dims="time", attrs={"units": "K"}),
                }
            ),
        }


class TestThresholdDataRetrieval:
    """Test explicit activity and variable selection for threshold inputs."""

    def test_selection_defers_unit_conversion_to_gui(self):
        """Do not convert units in both the backend query and the GUI."""
        selection = object.__new__(ThresholdParameters)
        param.Parameterized.__init__(selection)
        selection.param.units.objects = ["K", "degC"]
        selection.units = "degC"

        assert selection._selection_dict()["units"] is None

    def test_retrieve_selects_each_variable_and_converts_units(self):
        """Keep both activity results and convert each selected variable."""
        raw_data = _retrieve_threshold_data(_FakeSelection(), convert=False)
        data = _convert_threshold_units(raw_data, "degC")

        assert set(data) == {"WRF", "LOCA2"}
        assert data["WRF"].item() == 0
        assert data["LOCA2"].item() == 10
        assert data["WRF"].attrs["units"] == "degC"
        assert data["LOCA2"].attrs["units"] == "degC"

    def test_retrieve_rejects_missing_selected_variable(self):
        """Do not substitute another variable when a selected one is missing."""
        selection = _FakeSelection()
        selection.retrieve = lambda: {
            "WRF": xr.Dataset({"other": ("time", [1.0])}),
            "LOCA2": xr.Dataset({"tas": ("time", [2.0])}),
        }

        with pytest.raises(KeyError, match="selected variable 't2'"):
            _retrieve_threshold_data(selection)


class TestThresholdTransform:
    """Test threshold calculations for activity-separated input arrays."""

    def test_transform_keeps_all_activities_and_disables_default_smoothing(
        self, monkeypatch
    ):
        """Transform each activity and retain its label in the combined result."""
        calls = []

        def fake_count(data, **options):
            calls.append(options)
            return data

        threshold_module = importlib.import_module("climakitaegui.explore.thresholds")
        monkeypatch.setattr(threshold_module, "get_exceedance_count", fake_count)
        selection = object.__new__(ThresholdParameters)
        param.Parameterized.__init__(selection)
        selection.data_by_activity = {
            "WRF": xr.DataArray(
                [1.0], dims="time", coords={"time": [0]}, name="temperature"
            ),
            "LOCA2": xr.DataArray(
                [2.0], dims="time", coords={"time": [0]}, name="temperature"
            ),
        }

        result = selection.transform_data()

        assert result.activity_id.values.tolist() == ["WRF", "LOCA2"]
        assert result.sel(activity_id="LOCA2").item() == 2.0
        assert len(calls) == 2
        assert all(options["smoothing"] is UNSET for options in calls)

    def test_transform_counts_hourly_events_without_smoothing(self):
        """Run the released backend exceedance function with default panel options."""
        selection = object.__new__(ThresholdParameters)
        param.Parameterized.__init__(selection)
        selection.data_by_activity = {
            "WRF": xr.DataArray(
                [1.0] * 48,
                dims="time",
                coords={"time": pd.date_range("2020-01-01", periods=48, freq="h")},
                attrs={"frequency": "hourly", "units": "degC"},
                name="t2",
            )
        }
        selection.threshold_value = 0.0

        result = selection.transform_data()

        assert result.name == "Count"
        assert result.item() == 48.0


class TestThresholdPlot:
    """Test plots retain activity labels for mixed results."""

    def test_plot_groups_lines_by_activity_and_simulation(self):
        """Create a distinct plotted series for each activity and model."""
        data = xr.DataArray(
            np.ones((4, 2, 1, 2)),
            dims=("time", "simulation", "scenario", "activity_id"),
            coords={
                "time": pd.date_range("2020-01-01", periods=4),
                "simulation": ["wrf-model", "loca-model"],
                "scenario": ["ssp370"],
                "activity_id": ["WRF", "LOCA2"],
            },
            name="Count",
        )

        panel = plot_exceedance_count(data)
        dynamic_map = panel.objects[0].objects[0].object
        series = dynamic_map["ssp370"]

        assert set(series.keys()) == {
            ("wrf-model", "WRF"),
            ("wrf-model", "LOCA2"),
            ("loca-model", "WRF"),
            ("loca-model", "LOCA2"),
        }
