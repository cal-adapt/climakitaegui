"""Tests for ClimateData-backed warming-level calculations."""

from types import SimpleNamespace

import dask.array as da
import holoviews as hv
import numpy as np
import param
import pytest
import xarray as xr

from climakitaegui.core.data_interface import _load_variable_descriptions
from climakitaegui.explore.warming import (
    IPCCVisualize,
    WarmingLevelChoose,
    WarmingLevels,
    WarmingLevelVisualize,
    _normalize_warming_datasets,
    _unavailable_simulations,
    _warming_level_windows,
)


class TestWarmingLevelsCalculation:
    """Test result normalization and activity-specific snapshots."""

    def test_normalization_rejects_missing_selected_variable(self):
        """Do not plot an unrelated variable when the requested one is absent."""

        class FakeSelection:
            """Declare the selected activity and variable."""

            variable_ids_by_activity = {"WRF": "t2max"}

        with pytest.raises(KeyError, match="selected variable 't2max'"):
            _normalize_warming_datasets(
                FakeSelection(), {"WRF": xr.Dataset({"tasmax": ("time", [1.0])})}
            )

    def test_normalization_names_single_dataset_by_selected_activity(self):
        """Treat one returned Dataset as one activity, not as a mapping of variables."""

        class FakeSelection:
            """Declare one selected activity."""

            variable_ids_by_activity = {"WRF": "t2max"}

        dataset = xr.Dataset({"t2max": ("time", [1.0])})
        assert _normalize_warming_datasets(FakeSelection(), dataset) == {"WRF": dataset}

    def test_calculate_keeps_named_activities_and_selects_explicit_variables(self):
        """Calculate snapshots for the selected variable in each activity."""

        def make_dataset(variable_id, baseline, target):
            """Create a dataset with an unrelated variable before the target."""
            data = xr.DataArray(
                [[target, target], [baseline, baseline]],
                dims=("warming_level", "time_delta"),
                coords={"warming_level": [1.2, 1.5], "time_delta": [-1, 0]},
            ).expand_dims(sim=["model-r1"])
            return xr.Dataset(
                {
                    "unselected": data + 100,
                    variable_id: data,
                }
            )

        class FakeSelection:
            """Return named activity datasets and selected variable IDs."""

            variable_ids_by_activity = {"WRF": "t2max", "LOCA2": "tasmax"}
            warming_levels = ["1.2"]
            anom = "Yes"
            anomaly_reference_level = 1.5
            loca2_runtime_acknowledged = True

            def retrieve(self):
                """Return one dataset per selected activity."""
                return {
                    "WRF": make_dataset("t2max", baseline=10, target=8),
                    "LOCA2": make_dataset("tasmax", baseline=25, target=20),
                }

        explorer = WarmingLevels(wl_params=FakeSelection())

        result = explorer.calculate()

        assert set(result) == {"WRF", "LOCA2"}
        assert result["WRF"].name == "t2max"
        assert result["LOCA2"].name == "tasmax"
        assert result["WRF"].sel(warming_level="1.2").item() == -2
        assert result["LOCA2"].sel(warming_level="1.2").item() == -5
        assert set(explorer.sliced_data) == {"WRF", "LOCA2"}

    @pytest.mark.parametrize(
        "activities, acknowledged",
        [
            ({"LOCA2": "tasmax"}, False),
            ({"WRF": "t2max", "LOCA2": "tasmax"}, False),
            ({"LOCA2": "tasmax"}, True),
            ({"WRF": "t2max"}, False),
        ],
    )
    def test_calculate_requires_loca2_runtime_confirmation(
        self, activities, acknowledged
    ):
        """Block LOCA2 retrieval until confirmed without blocking WRF."""

        class FakeSelection:
            """Record retrievals for the selected activities."""

            variable_ids_by_activity = activities
            warming_levels = ["2.0"]
            anom = "No"
            anomaly_reference_level = 0.8
            loca2_runtime_acknowledged = acknowledged
            retrievals = 0

            def retrieve(self):
                """Return small warming windows for each activity."""
                self.retrievals += 1
                data = xr.DataArray(
                    [[[3.0, 5.0]]],
                    dims=("warming_level", "sim", "time_delta"),
                    coords={"warming_level": [2.0], "sim": ["model"]},
                )
                return {
                    activity: xr.Dataset({variable: data})
                    for activity, variable in activities.items()
                }

        selection = FakeSelection()
        explorer = WarmingLevels(wl_params=selection)
        if "LOCA2" in activities and not acknowledged:
            with pytest.raises(ValueError, match="Confirm the runtime warning"):
                explorer.calculate()
            assert selection.retrievals == 0
            selection.loca2_runtime_acknowledged = True

        result = explorer.calculate()

        assert selection.retrievals == 1
        snapshots = result.values() if isinstance(result, dict) else [result]
        assert all(snapshot.item() == 4.0 for snapshot in snapshots)


class TestWarmingLevelAnomalies:
    """Test reference-window anomaly calculations."""

    def test_unavailable_simulations_are_identified_for_the_view(self):
        """List simulations with no target or reference data."""
        snapshot = xr.DataArray(
            [[1.0, 2.0], [np.nan, np.nan]],
            dims=("simulation", "lat"),
            coords={"simulation": ["available", "missing"], "lat": [35, 36]},
        )

        assert _unavailable_simulations(snapshot) == ["missing"]

    def test_absolute_warming_snapshot_does_not_subtract_reference(self):
        """Return the target-window mean when anomaly mode is off."""
        data = xr.DataArray(
            [[[3.0, 7.0]]],
            dims=("warming_level", "sim", "time_delta"),
            coords={
                "warming_level": [2.0],
                "sim": ["sim-a"],
                "time_delta": [-1, 0],
            },
            name="temperature",
            attrs={"units": "K"},
        )

        _, snapshots = _warming_level_windows(
            data,
            warming_levels=["2.0"],
            anomaly=False,
            reference_level=1.5,
        )

        assert snapshots.sel(warming_level="2.0", sim="sim-a").item() == 5.0
        assert "anomaly_reference_warming_level" not in snapshots.attrs

    def test_reference_choices_keep_cooler_targets_and_exclude_equal_target(self):
        """Use the selected reference level and retain lower target levels."""
        selection = object.__new__(WarmingLevelChoose)
        param.Parameterized.__init__(selection)
        selection.approach = "Warming Level"

        assert selection.anom_reference == "historical (0.8 degC)"
        assert selection.anomaly_reference_level == 0.8
        assert "0.8" not in selection.warming_levels
        assert "1.2" in selection.warming_levels
        assert selection._selection_dict()["warming_level"] == list(
            np.asarray([0.8, 1.0, 1.2, 1.5, 2.0, 2.5, 3.0, 4.0])
        )

        selection.anom_reference = "present day (1.5 deg C)"

        assert selection.anomaly_reference_level == 1.5
        assert "1.5" not in selection.warming_levels
        assert "1.2" in selection.warming_levels
        assert 1.5 in selection._selection_dict()["warming_level"]

    def test_missing_reference_window_stays_unavailable_per_simulation(self):
        """Retain simulations with missing reference data as NaN results."""
        data = xr.DataArray(
            [
                [[8.0], [9.0]],
                [[10.0], [np.nan]],
            ],
            dims=("warming_level", "sim", "time_delta"),
            coords={
                "warming_level": [1.2, 1.5],
                "sim": ["sim-a", "sim-b"],
                "time_delta": [0],
            },
            name="temperature",
        )

        _, snapshots = _warming_level_windows(
            data,
            warming_levels=["1.2"],
            anomaly=True,
            reference_level=1.5,
        )

        assert snapshots.sel(warming_level="1.2").sim.values.tolist() == [
            "sim-a",
            "sim-b",
        ]
        assert snapshots.sel(warming_level="1.2", sim="sim-a").item() == -2.0
        assert np.isnan(snapshots.sel(warming_level="1.2", sim="sim-b").item())

    def test_anomaly_uses_each_simulation_reference_and_keeps_cooler_targets(self):
        """Subtract each simulation's reference mean from its target window."""
        data = xr.DataArray(
            [
                [[8.0, 10.0], [21.0, 25.0]],
                [[10.0, 14.0], [20.0, 22.0]],
            ],
            dims=("warming_level", "sim", "time_delta"),
            coords={
                "warming_level": [1.2, 1.5],
                "sim": ["sim-a", "sim-b"],
                "time_delta": [-1, 0],
            },
            name="temperature",
            attrs={"units": "K"},
        )

        windows, snapshots = _warming_level_windows(
            data,
            warming_levels=["1.2"],
            anomaly=True,
            reference_level=1.5,
        )

        np.testing.assert_allclose(snapshots.sel(warming_level="1.2"), [-3.0, 2.0])
        np.testing.assert_allclose(
            windows.sel(warming_level="1.2"),
            [[-4.0, -2.0], [0.0, 4.0]],
        )
        assert snapshots.attrs["units"] == "K"
        assert snapshots.attrs["anomaly_reference_warming_level"] == 1.5


class TestIPCCVisualize:
    """Test the IPCC warming trajectory view."""

    def test_plot_all_scenarios_returns_overlay(self):
        """Keep the existing all-scenario IPCC plot available."""
        visualizer = IPCCVisualize()

        plot = visualizer.plot_warming_trajectories(warming_level=1.5)

        assert isinstance(plot, hv.core.overlay.Overlay)


class TestWarmingLevelVisualize:
    """Test postage stamps built from lazy ClimateData snapshots."""

    def test_compute_stamps_loads_lazy_snapshots_and_lists_missing_runs(self):
        """Compute lazy snapshots once, then build stamps for every level."""
        sims = [f"wrf_ucla_model{i}_ssp370_r1i1p1f1" for i in range(3)]
        values = np.random.default_rng(0).random((2, 3, 4, 4))
        values[0, 1] = np.nan
        snapshots = xr.DataArray(
            da.from_array(values, chunks=1),
            dims=("warming_level", "all_sims", "lat", "lon"),
            coords={
                "warming_level": ["1.5", "2.0"],
                "all_sims": sims,
                "lat": np.linspace(34, 35, 4),
                "lon": np.linspace(-120, -119, 4),
            },
            name="t2max",
            attrs={"units": "degC"},
        )
        wl_params = SimpleNamespace(
            _variable_descriptions=_load_variable_descriptions(),
            anom="No",
            variable="Maximum air temperature at 2m",
            warming_level_window=5,
        )
        visualizer = WarmingLevelVisualize(
            gwl_snapshots=snapshots,
            wl_params=wl_params,
            warming_levels=["1.5", "2.0"],
        )

        visualizer.compute_stamps()

        assert isinstance(visualizer.gwl_snapshots.data, np.ndarray)
        assert set(visualizer.main_stamps) == {"1.5", "2.0"}
        assert set(visualizer.stats_stamps) == {"1.5", "2.0"}
