"""Tests for the ClimateData-backed threshold panel."""

import xarray as xr
import pytest

from climakitaegui.explore.thresholds import (
    _convert_threshold_units,
    _retrieve_threshold_data,
)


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
