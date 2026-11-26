"""Tests for the public DataArray plotting helper."""

import holoviews as hv
import numpy as np
import xarray as xr

from climakitaegui.core.data_view import view


class TestView:
    """Test plots for ClimateData-compatible DataArray inputs."""

    def test_view_creates_plot_for_spatial_dataarray(self):
        """Create a map from a DataArray with latitude and longitude dimensions."""
        data = xr.DataArray(
            np.arange(4).reshape(2, 2),
            dims=("lat", "lon"),
            coords={"lat": [35.0, 36.0], "lon": [-120.0, -119.0]},
            name="Maximum air temperature at 2m",
            attrs={"units": "degC", "frequency": "daily"},
        )

        plot = view(data)

        assert isinstance(plot, hv.Image)
