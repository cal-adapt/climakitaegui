"""Tests for the ClimateData-backed threshold panel."""

import importlib

import pandas as pd
import panel as pn
import param
import pytest
import xarray as xr
from climakitae.core.constants import UNSET

from climakitaegui.explore.threshold_tools import (
    _split_sim_dimension,
    plot_exceedance_count,
)
from climakitaegui.explore.thresholds import (
    ThresholdParameters,
    _convert_threshold_units,
    _retrieve_threshold_data,
    _threshold_result_view,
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

    def test_retrieve_accepts_single_activity_dataset(self):
        """Do not treat Dataset variable names as activity identifiers."""
        selection = _FakeSelection()
        selection.variable_ids_by_activity = {"WRF": "t2"}
        dataset = selection.retrieve()["WRF"]
        selection.retrieve = lambda: dataset

        result = _retrieve_threshold_data(selection, convert=False)

        assert set(result) == {"WRF"}
        xr.testing.assert_identical(result["WRF"], dataset["t2"])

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

        assert set(result) == {"WRF", "LOCA2"}
        assert result["WRF"].item() == 1.0
        assert result["LOCA2"].item() == 2.0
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

        assert result["WRF"].name == "Count"
        assert result["WRF"].item() == 48.0


class TestThresholdPlot:
    """Test plots retain activity labels for mixed results."""

    def test_mixed_results_use_separate_activity_tabs(self, monkeypatch):
        """Keep each activity's model set and metadata in its own tab."""
        threshold_module = importlib.import_module("climakitaegui.explore.thresholds")
        monkeypatch.setattr(
            threshold_module, "exceedance_plot_title", lambda result: result.name
        )
        monkeypatch.setattr(
            threshold_module, "exceedance_plot_subtitle", lambda result: "subtitle"
        )
        monkeypatch.setattr(
            threshold_module,
            "plot_exceedance_count",
            lambda result: pn.pane.Str("plot"),
        )
        results = {
            "WRF": xr.DataArray([1.0], dims="time", name="t2"),
            "LOCA2": xr.DataArray([2.0], dims="time", name="tas"),
        }

        view = _threshold_result_view(results)

        assert isinstance(view, pn.Tabs)
        assert view._names == ["WRF", "LOCA2"]

    def test_single_activity_keeps_a_simple_plot(self, monkeypatch):
        """Do not add an activity tab when only one result is selected."""
        threshold_module = importlib.import_module("climakitaegui.explore.thresholds")
        monkeypatch.setattr(
            threshold_module, "exceedance_plot_title", lambda result: result.name
        )
        monkeypatch.setattr(
            threshold_module, "exceedance_plot_subtitle", lambda result: "subtitle"
        )
        monkeypatch.setattr(
            threshold_module,
            "plot_exceedance_count",
            lambda result: pn.pane.Str("plot"),
        )

        view = _threshold_result_view(
            {"WRF": xr.DataArray([1.0], dims="time", name="t2")}
        )

        assert isinstance(view, pn.Column)
        assert not isinstance(view, pn.Tabs)


class TestExceedanceCountPlot:
    """Test the exceedance plot with ClimateData result dimensions."""

    def setup_method(self):
        """Build counts with a ClimateData ``sim`` dimension."""
        self.counts = xr.DataArray(
            [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]],
            dims=("sim", "time"),
            coords={
                "sim": [
                    "LOCA2_UCSD_ACCESS-CM2_ssp245_r1i1p1f1",
                    "LOCA2_UCSD_ACCESS-CM2_ssp370_r1i1p1f1",
                    "LOCA2_UCSD_MIROC6_ssp370_r1i1p1f1",
                ],
                "time": pd.date_range("2030-01-01", periods=2, freq="YS"),
            },
            name="Count",
        )

    def test_split_sim_dimension_separates_model_and_scenario(self):
        """Use the model and member as the line, and the SSP as the selector."""
        result = _split_sim_dimension(self.counts)

        assert set(result.dims) == {"simulation", "scenario", "time"}
        assert sorted(result.scenario.values) == ["SSP 2-4.5", "SSP 3-7.0"]
        assert result.sel(
            simulation="MIROC6_r1i1p1f1", scenario="SSP 3-7.0"
        ).values.tolist() == [5.0, 6.0]
        assert (
            result.sel(simulation="MIROC6_r1i1p1f1", scenario="SSP 2-4.5")
            .isnull()
            .all()
        )

    def test_split_sim_dimension_keeps_unparsed_labels(self):
        """Plot labels that do not follow the pattern as simulations."""
        counts = self.counts.assign_coords(sim=["a", "b", "c"])

        result = _split_sim_dimension(counts)

        assert result.dims == ("simulation", "time")
        assert result.simulation.values.tolist() == ["a", "b", "c"]

    @pytest.mark.parametrize("unparsed", [False, True])
    def test_plot_accepts_climatedata_sim_dimension(self, unparsed):
        """Render current threshold results without legacy dimensions."""
        counts = (
            self.counts.assign_coords(sim=["a", "b", "c"]) if unparsed else self.counts
        )

        assert isinstance(plot_exceedance_count(counts), pn.Column)
