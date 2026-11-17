"""Tests for ClimateData-backed warming-level calculations."""

import numpy as np
import param
import xarray as xr

from climakitaegui.explore.warming import WarmingLevelChoose, _warming_level_windows


class TestWarmingLevelAnomalies:
    """Test reference-window anomaly calculations."""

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

        np.testing.assert_allclose(
            snapshots.sel(warming_level="1.2"), [-3.0, 2.0]
        )
        np.testing.assert_allclose(
            windows.sel(warming_level="1.2"),
            [[-4.0, -2.0], [0.0, 4.0]],
        )
        assert snapshots.attrs["units"] == "K"
        assert snapshots.attrs["anomaly_reference_warming_level"] == 1.5
