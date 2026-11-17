"""Tests for ClimateData-backed warming-level calculations."""

import numpy as np
import xarray as xr

from climakitaegui.explore.warming import _warming_level_windows


class TestWarmingLevelAnomalies:
    """Test reference-window anomaly calculations."""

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
