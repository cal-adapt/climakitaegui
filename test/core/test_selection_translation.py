"""Tests for ClimateData selector query translation."""

from unittest.mock import patch

import dask.array as da
import geopandas as gpd
import param
import xarray as xr
from shapely.geometry import Point, box

from climakitaegui.core.data_interface import ClimateDataSelection, _build_queries


class _FakeSelectionSession:
    """Keep a query and return controlled catalog options."""

    def __init__(self, activity_id):
        self.activity_id = activity_id
        self.selection = {}

    def clear_selection(self, field):
        self.selection.pop(field, None)

    def set_selections(self, changes):
        self.selection.update(changes)

    def retrieve(self):
        """Return one lazy dataset for the selected variable."""
        variable_id = self.selection["variable_id"]
        return xr.Dataset({variable_id: ("time", da.from_array([1.0], chunks=1))})

    def options(self, field):
        if field == "variable_id":
            if self.selection.get("table_id") == "day":
                return {"WRF": ["t2max"], "LOCA2": ["tasmax"]}[self.activity_id]
            return {"WRF": ["t2"], "LOCA2": ["tas"]}[self.activity_id]
        if field == "experiment_id":
            return ["historical", "reanalysis", "ssp245"]
        if field == "source_id":
            return {"WRF": ["wrf-model"], "LOCA2": ["loca-model"]}[self.activity_id]
        return []


class _FakeOptionFactory:
    """Return controlled boundary and catalog options."""

    def get_catalog_options(self, field, query=None):
        return []

    def get_boundaries(self, boundary_type=None):
        if boundary_type is None:
            return ["none", "lat/lon", "states"]
        return ["CA"]


class _FakeDataCatalog:
    """Provide empty station data and a boundary accessor placeholder."""

    boundaries = object()

    def __getitem__(self, key):
        if key == "stations":
            return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
        raise KeyError(key)


def _variable_description(
    variable_id,
    downscaling_method,
    *,
    timescale="monthly",
    display_name="Air Temperature at 2m",
):
    """Create one visible variable metadata record for a test."""
    return {
        "variable_id": variable_id,
        "downscaling_method": downscaling_method,
        "timescale": timescale,
        "unit": "K",
        "display_name": display_name,
        "extended_description": "Air temperature.",
        "colormap": "ae_orange",
        "show": "TRUE",
    }


class TestSelectionTranslation:
    """Test translation from GUI selections to per-activity queries."""

    def test_selector_filters_stations_to_selected_boundary(self):
        """Show only stations that intersect the selected map area."""
        stations = gpd.GeoDataFrame(
            {
                "station": ["inside", "outside"],
                "geometry": [Point(-122, 37), Point(-120, 37)],
            },
            crs="EPSG:4326",
        )

        class FakeBoundaries:
            """Provide one controlled state geometry."""

            def get_states(self, state):
                """Return the requested test geometry."""
                assert state == "CA"
                return gpd.GeoDataFrame(
                    geometry=[box(-123, 36, -121, 38)],
                    crs="EPSG:4326",
                )

        class FakeDataCatalog:
            """Provide stations and public boundary accessors."""

            boundaries = FakeBoundaries()

            def __getitem__(self, key):
                """Return the station geometry table."""
                assert key == "stations"
                return stations

        selection = ClimateDataSelection(
            session_factory=lambda activity: _FakeSelectionSession(activity),
            option_factory=_FakeOptionFactory(),
            data_catalog=FakeDataCatalog(),
            variable_descriptions=[
                _variable_description("t2", "Dynamical", timescale="monthly, hourly"),
            ],
        )
        selection.data_type = "Stations"
        selection.area_subset = "states"
        selection.cached_area = ["CA"]

        assert selection.param.stations.objects == ["inside"]

    def test_selector_owns_activity_query_without_legacy_base(self):
        """Create a GUI selection with persistent public ClimateData state."""
        sessions = {}

        selection = ClimateDataSelection(
            session_factory=lambda activity: sessions.setdefault(
                activity, _FakeSelectionSession(activity)
            ),
            option_factory=_FakeOptionFactory(),
            data_catalog=_FakeDataCatalog(),
            variable_descriptions=[
                _variable_description("t2", "Dynamical"),
            ],
        )

        assert selection.variable_ids_by_activity == {"WRF": "t2"}
        assert sessions["WRF"].selection["institution_id"] == "UCLA"
        assert "data_interface" not in sessions["WRF"].selection

    def test_selector_keeps_mixed_activity_variables_and_models_separate(self):
        """Build independent WRF and LOCA2 queries from one selector."""
        sessions = {}
        descriptions = [
            _variable_description(
                "t2max", "Dynamical", timescale="daily", display_name="Max Temperature"
            ),
            _variable_description(
                "tasmax",
                "Statistical",
                timescale="daily",
                display_name="Max Temperature",
            ),
        ]
        selection = ClimateDataSelection(
            session_factory=lambda activity: sessions.setdefault(
                activity, _FakeSelectionSession(activity)
            ),
            option_factory=_FakeOptionFactory(),
            data_catalog=_FakeDataCatalog(),
            variable_descriptions=descriptions,
        )

        selection.downscaling_method = "Dynamical+Statistical"
        selection.variable = "Max Temperature"
        selection.simulation = ["wrf-model", "loca-model"]

        assert sessions["WRF"].selection["variable_id"] == "t2max"
        assert sessions["LOCA2"].selection["variable_id"] == "tasmax"
        assert sessions["WRF"].selection["source_id"] == ["wrf-model"]
        assert sessions["LOCA2"].selection["source_id"] == ["loca-model"]
        assert sessions["WRF"].selection["institution_id"] == "UCLA"
        assert "institution_id" not in sessions["LOCA2"].selection

    def test_retrieve_returns_named_lazy_results_for_mixed_activities(self):
        """Return separate lazy datasets for mixed WRF and LOCA2 selections."""
        sessions = {}
        selection = ClimateDataSelection(
            session_factory=lambda activity: sessions.setdefault(
                activity, _FakeSelectionSession(activity)
            ),
            option_factory=_FakeOptionFactory(),
            data_catalog=_FakeDataCatalog(),
            variable_descriptions=[
                _variable_description(
                    "t2max",
                    "Dynamical",
                    timescale="daily",
                    display_name="Max Temperature",
                ),
                _variable_description(
                    "tasmax",
                    "Statistical",
                    timescale="daily",
                    display_name="Max Temperature",
                ),
            ],
        )
        selection.downscaling_method = "Dynamical+Statistical"
        selection.variable = "Max Temperature"

        results = selection.retrieve()

        assert set(results) == {"WRF", "LOCA2"}
        assert list(results["WRF"].data_vars) == ["t2max"]
        assert list(results["LOCA2"].data_vars) == ["tasmax"]
        assert isinstance(results["WRF"]["t2max"].data, da.Array)
        assert isinstance(results["LOCA2"]["tasmax"].data, da.Array)

    def test_retrieve_applies_area_average_to_gridded_results(self):
        """Apply the existing area-average helper after data retrieval."""
        selection = ClimateDataSelection(
            session_factory=lambda activity: _FakeSelectionSession(activity),
            option_factory=_FakeOptionFactory(),
            data_catalog=_FakeDataCatalog(),
            variable_descriptions=[_variable_description("t2", "Dynamical")],
        )
        selection.area_average = "Yes"

        with patch(
            "climakitae.util.utils.area_average", side_effect=lambda dataset: dataset
        ) as area_average:
            result = selection.retrieve()

        assert list(result.data_vars) == ["t2"]
        area_average.assert_called_once_with(result)

    def test_build_queries_keeps_mixed_activities_and_user_processors_separate(self):
        """Build one query for each activity and preserve selection transforms."""
        selection = {
            "downscaling_method": "Dynamical+Statistical",
            "data_type": "Gridded",
            "approach": "Time",
            "timescale": "daily",
            "resolution": "3 km",
            "scenario_historical": ["Historical Climate"],
            "scenario_ssp": ["SSP 2-4.5"],
            "time_slice": (2030, 2040),
            "area_subset": "CA counties",
            "cached_area": ["Alameda County"],
            "units": "degC",
            "area_average": "No",
            "stations": [],
            "simulation": [],
        }

        queries = _build_queries(
            selection,
            variable_ids={"WRF": "t2max", "LOCA2": "tasmax"},
        )

        assert set(queries) == {"WRF", "LOCA2"}
        assert queries["WRF"]["institution_id"] == "UCLA"
        assert "institution_id" not in queries["LOCA2"]
        for activity, variable_id in (("WRF", "t2max"), ("LOCA2", "tasmax")):
            query = queries[activity]
            assert query["catalog"] == "cadcat"
            assert query["activity_id"] == activity
            assert query["variable_id"] == variable_id
            assert query["table_id"] == "day"
            assert query["grid_label"] == "d03"
            assert query["experiment_id"] == ["historical", "ssp245"]
            assert query["processes"] == {
                "clip": ["Alameda County"],
                "time_slice": (2030, 2040),
                "convert_units": "degC",
            }

    def test_build_queries_maps_station_and_warming_level_modes(self):
        """Map station correction and warming-level selections to processors."""
        station_selection = {
            "downscaling_method": "Dynamical",
            "data_type": "Stations",
            "approach": "Time",
            "timescale": "hourly",
            "resolution": "9 km",
            "scenario_historical": ["Historical Climate"],
            "scenario_ssp": [],
            "time_slice": (2010, 2014),
            "area_subset": "none",
            "cached_area": [],
            "units": None,
            "area_average": "No",
            "stations": ["KSAC"],
            "simulation": [],
        }
        station_query = _build_queries(station_selection, variable_ids={"WRF": "t2"})[
            "WRF"
        ]
        assert station_query["processes"]["bias_adjust_model_to_station"] == {
            "stations": ["KSAC"]
        }

        warming_selection = {
            **station_selection,
            "data_type": "Gridded",
            "approach": "Warming Level",
            "warming_level": [1.5, 2.0],
            "warming_level_window": 10,
            "warming_level_months": [12, 1, 2],
            "stations": [],
        }
        warming_query = _build_queries(
            warming_selection, variable_ids={"WRF": "t2max"}
        )["WRF"]
        assert "experiment_id" not in warming_query
        assert warming_query["processes"] == {
            "warming_level": {
                "warming_levels": [1.5, 2.0],
                "warming_level_window": 10,
                "warming_level_months": [12, 1, 2],
            }
        }

    def test_selection_snapshot_passes_warming_level_months(self):
        """Preserve selected months from GUI state through query translation."""
        selection = object.__new__(ClimateDataSelection)
        param.Parameterized.__init__(selection)
        selection.approach = "Warming Level"
        selection.warming_level = [1.5, 2.0]
        selection.warming_level_months = [12, 1, 2]

        query = _build_queries(
            selection._selection_dict(),
            variable_ids={"WRF": "t2max"},
        )["WRF"]

        assert query["processes"]["warming_level"]["warming_level_months"] == [
            12,
            1,
            2,
        ]
