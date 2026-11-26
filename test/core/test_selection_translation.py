"""Tests for ClimateData selector query translation."""

from unittest.mock import patch

import dask.array as da
import geopandas as gpd
import panel as pn
import param
import pytest
import xarray as xr
from shapely.geometry import Point, box

from climakitaegui.core.data_interface import (
    ClimateDataSelection,
    Select,
    _build_queries,
    _select_general_use_projections,
)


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


class TestSelectionWidgets:
    """Test the notebook controls with real Panel bindings."""

    @pytest.fixture
    def selection(self):
        """Create a selector with controlled catalog and boundary options."""

        class Options(_FakeOptionFactory):
            """Expose two counties and their boundary category."""

            def get_boundaries(self, boundary_type=None):
                """Return category names or searchable location names."""
                if boundary_type is None:
                    return ["none", "lat/lon", "states", "CA counties"]
                if boundary_type == "CA counties":
                    return ["Alameda", "Contra Costa"]
                return ["CA"]

        class Boundaries:
            """Provide small county shapes without accessing remote data."""

            def get_counties(self, county):
                """Return geometry for the selected test county."""
                regions = {
                    "Alameda": box(-123, 37, -122, 38),
                    "Contra Costa": box(-122, 37, -121, 38),
                }
                return gpd.GeoDataFrame(geometry=[regions[county]], crs="EPSG:4326")

        catalog = _FakeDataCatalog()
        catalog.boundaries = Boundaries()
        return Select(
            session_factory=_FakeSelectionSession,
            option_factory=Options(),
            data_catalog=catalog,
            variable_descriptions=[_variable_description("t2", "Dynamical")],
        )

    def test_default_view_limits_controls_to_warming_data(self, selection):
        """Start with historical warming and omit removed or advanced controls."""
        panel = selection.show()
        query = selection._activity_sessions["WRF"].selection
        assert query["processes"]["warming_level"]["warming_levels"] == [0.8]
        widgets = panel.select(pn.widgets.Widget)
        assert not panel.select(pn.widgets.RangeSlider)
        assert not panel.select(pn.widgets.IntSlider)
        assert all(widget.name != "Stations" for widget in widgets)
        assert all(
            "Stations" not in widget.options
            for widget in widgets
            if hasattr(widget, "options")
        )
        assert all(
            "Time" not in widget.options
            for widget in widgets
            if hasattr(widget, "options")
        )

    def test_advanced_switch_updates_visible_controls_and_query(self, selection):
        """Show time controls only in advanced mode and restore warming on exit."""
        panel = selection.show()
        advanced = panel.select(pn.widgets.Checkbox)[0]
        advanced.value = True
        approach = next(
            widget
            for widget in panel.select(pn.widgets.RadioBoxGroup)
            if "Time" in widget.options
        )
        approach.value = "Time"
        historical = next(
            widget
            for widget in panel.select(pn.widgets.CheckBoxGroup)
            if "Historical Climate" in widget.options
        )
        historical.value = ["Historical Climate"]
        time_range = panel.select(pn.widgets.RangeSlider)[0]
        time_range.value = (2001, 2002)
        query = selection._activity_sessions["WRF"].selection
        assert query["processes"]["time_slice"] == (2001, 2002)
        assert "warming_level" not in query["processes"]
        assert not panel.select(pn.widgets.IntSlider)
        advanced.value = False
        assert not panel.select(pn.widgets.RangeSlider)
        query = selection._activity_sessions["WRF"].selection
        assert query["processes"]["warming_level"]["warming_levels"] == [0.8]

    def test_location_widget_updates_options_and_keeps_multiple_counties(
        self, selection
    ):
        """Choose, clear, and replace named counties through the searchable widget."""
        panel = selection.show()
        subset = next(
            widget
            for widget in panel.select(pn.widgets.Select)
            if widget.name == "Subset the data by..."
        )
        location = panel.select(pn.widgets.MultiChoice)[0]
        assert location.options == []
        assert "lat/lon" not in subset.options
        subset.value = "CA counties"
        assert set(location.options) == {"Alameda", "Contra Costa"}
        location.value = ["Contra Costa"]
        query = selection._activity_sessions["WRF"].selection
        assert query["processes"]["clip"] == ["Contra Costa"]
        location.value = ["Alameda", "Contra Costa"]
        query = selection._activity_sessions["WRF"].selection
        assert query["processes"]["clip"] == ["Alameda", "Contra Costa"]
        location.value = []
        assert selection.cached_area == []
        with pytest.raises(ValueError, match="Select at least one spatial boundary"):
            selection.retrieve()
        location.value = ["Alameda"]
        query = selection._activity_sessions["WRF"].selection
        assert query["processes"]["clip"] == ["Alameda"]

    def test_retrieve_button_stores_and_displays_dataset(self, selection):
        """Retrieve from the form and expose the Dataset and selected variable."""
        panel = selection.show()
        button = next(
            widget
            for widget in panel.select(pn.widgets.Button)
            if widget.name == "Retrieve data"
        )
        button.clicks += 1
        assert list(selection.dataset.data_vars) == ["t2"]
        assert selection.data.name == "t2"
        assert not button.disabled
        output = panel.select(pn.pane.HTML)[-1].object
        assert "xarray" in output and "t2" in output

    def test_retrieve_button_reports_errors(self, selection):
        """Show a retrieval error in the form instead of raising it."""
        panel = selection.show()
        button = next(
            widget
            for widget in panel.select(pn.widgets.Button)
            if widget.name == "Retrieve data"
        )
        with patch.object(
            selection, "retrieve", side_effect=ValueError("Select a location")
        ):
            button.clicks += 1
        status = [pane.object for pane in panel.select(pn.pane.Markdown)]
        assert "Retrieval failed: Select a location" in status
        assert selection.dataset is None
        assert not button.disabled

    @pytest.mark.parametrize(
        "resolution, grid_label, bounds",
        [
            ("9 km", "d02", (-138.42117, 22.26711, -94.93689, 57.58068)),
            ("45 km", "d01", (-156.82317, 9.47563, -84.18701, 67.32867)),
            ("3 km", "d03", (-127.95593, 29.97894, -111.23247, 44.89990)),
        ],
    )
    def test_resolution_widget_keeps_map_geometry_label_and_query_consistent(
        self, selection, resolution, grid_label, bounds
    ):
        """Match the displayed domain and annotation to the selected data grid."""
        panel = selection.show()
        grid = next(
            widget
            for widget in panel.select(pn.widgets.RadioBoxGroup)
            if "9 km" in widget.options
        )
        grid.value = resolution
        figure = panel.select(pn.pane.Matplotlib)[0].object
        axes = figure.axes[0]
        assert [text.get_text() for text in axes.texts] == [resolution]
        domain = list(axes.collections[0]._feature.geometries())[0]
        assert domain.bounds == pytest.approx(bounds, abs=0.00001)
        query = selection._activity_sessions["WRF"].selection
        assert query["grid_label"] == grid_label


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

    def test_retrieval_status_and_close_cover_activity_session(self):
        """Expose current worker state and close its session."""

        class StatefulSession(_FakeSelectionSession):
            """Provide the worker state required by ClimateDataSelection."""

            def __init__(self, activity_id):
                """Initialize query state and retrieval status."""
                super().__init__(activity_id)
                self.status = "idle"
                self.error = ""
                self.message = ""
                self.result_is_stale = False
                self.closed = False

            def close(self):
                """Record session cleanup."""
                self.closed = True

        sessions = {}

        def make_session(activity_id):
            """Create and record one activity session."""
            session = StatefulSession(activity_id)
            sessions[activity_id] = session
            return session

        selection = ClimateDataSelection(
            session_factory=make_session,
            option_factory=_FakeOptionFactory(),
            data_catalog=_FakeDataCatalog(),
            variable_descriptions=[_variable_description("t2", "Dynamical")],
        )
        session = sessions["WRF"]

        assert selection.retrieval_status == "idle"
        session.status = "running"
        assert selection.retrieval_status == "running"
        session.status = "succeeded"
        session.result_is_stale = True
        assert selection.retrieval_status == "stale"
        session.result_is_stale = False
        assert selection.retrieval_status == "succeeded"
        session.status = "failed"
        session.error = "Backend failed."
        assert selection.retrieval_status == "failed"
        assert selection.retrieval_error == "Backend failed."

        selection.close()

        assert session.closed

    def test_switching_activity_requests_cancellation_of_inactive_jobs(self):
        """Stop a WRF job when the user changes the selector to LOCA2."""

        class CancellableSession(_FakeSelectionSession):
            """Record cancellation requests for an active worker."""

            def __init__(self, activity_id):
                """Initialize a pending retrieval."""
                super().__init__(activity_id)
                self.status = "running"
                self.cancel_requested = False

            def cancel(self):
                """Record that the old activity was cancelled."""
                self.cancel_requested = True
                return False

        sessions = {}

        def make_session(activity_id):
            """Create and record one activity session."""
            session = CancellableSession(activity_id)
            sessions[activity_id] = session
            return session

        selection = ClimateDataSelection(
            session_factory=make_session,
            option_factory=_FakeOptionFactory(),
            data_catalog=_FakeDataCatalog(),
            variable_descriptions=[
                _variable_description("t2", "Dynamical"),
                _variable_description("tas", "Statistical"),
            ],
        )

        selection.downscaling_method = "Statistical"

        assert sessions["WRF"].cancel_requested
        assert selection.variable_ids_by_activity == {"LOCA2": "tas"}

    def test_selector_rejects_combined_wrf_and_loca2_method(self):
        """Do not allow one selection to request both WRF and LOCA2 data."""
        selection = ClimateDataSelection(
            session_factory=lambda activity: _FakeSelectionSession(activity),
            option_factory=_FakeOptionFactory(),
            data_catalog=_FakeDataCatalog(),
            variable_descriptions=[_variable_description("t2", "Dynamical")],
        )

        assert selection.param.downscaling_method.objects == [
            "Dynamical",
            "Statistical",
        ]
        with pytest.raises(ValueError):
            selection.downscaling_method = "Dynamical+Statistical"
        with pytest.raises(ValueError, match="Unsupported downscaling method"):
            _build_queries(
                {"downscaling_method": "Dynamical+Statistical"},
                variable_ids={"WRF": "t2", "LOCA2": "tas"},
            )

    def test_selector_hides_wrf_models_without_bias_adjustment(self):
        """Offer only bias-adjusted WRF models and the ERA5 reanalysis."""

        class ModelSession(_FakeSelectionSession):
            """Return adjusted, unadjusted, and reanalysis WRF sources."""

            def options(self, field):
                if field == "source_id":
                    return ["CESM2", "EC-Earth3", "ERA5", "FGOALS-g3"]
                return super().options(field)

        selection = ClimateDataSelection(
            session_factory=ModelSession,
            option_factory=_FakeOptionFactory(),
            data_catalog=_FakeDataCatalog(),
            variable_descriptions=[_variable_description("t2", "Dynamical")],
        )

        assert selection.param.simulation.objects == ["EC-Earth3", "ERA5"]
        selection.simulation = ["CESM2", "EC-Earth3"]
        assert selection.simulation == ["EC-Earth3"]
        assert "CESM2" in selection._data_warning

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

    def test_build_queries_maps_loca2_selection_and_user_processors(self):
        """Build one LOCA2 query and preserve selection transforms."""
        selection = {
            "downscaling_method": "Statistical",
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
            variable_ids={"LOCA2": "tasmax"},
        )

        assert set(queries) == {"LOCA2"}
        query = queries["LOCA2"]
        assert "institution_id" not in query
        assert query["catalog"] == "cadcat"
        assert query["activity_id"] == "LOCA2"
        assert query["variable_id"] == "tasmax"
        assert query["table_id"] == "day"
        assert query["grid_label"] == "d03"
        assert query["experiment_id"] == ["historical", "ssp245"]
        assert query["processes"] == {
            "clip": ["Alameda County"],
            "time_slice": (2030, 2040),
            "convert_units": "degC",
        }

    def test_build_queries_defaults_loca2_to_general_use_projections(self):
        """Request only GUP models when no LOCA2 model is selected."""
        selection = {
            "downscaling_method": "Statistical",
            "approach": "Time",
            "scenario_historical": ["Historical Climate"],
            "simulation": [],
        }

        query = _build_queries(selection, variable_ids={"LOCA2": "tasmax"})["LOCA2"]

        assert query["source_id"] == [
            "ACCESS-CM2",
            "EC-Earth3",
            "FGOALS-g3",
            "MIROC6",
            "MPI-ESM1-2-HR",
        ]
        with pytest.raises(ValueError, match="General Use Projections"):
            _build_queries(
                {**selection, "simulation": ["CESM2-LENS"]},
                variable_ids={"LOCA2": "tasmax"},
            )

    def test_select_general_use_projections_keeps_exact_members(self):
        """Keep GUP model and member pairs in both backend label formats."""
        labels = [
            "loca2_ucsd_mpi-esm1-2-hr_ssp370_r3i1p1f1",
            "loca2_ucsd_mpi-esm1-2-hr_ssp370_r1i1p1f1",
            "LOCA2_UCSD_EC-Earth3_ssp245_mon_d03_r1i1p1f1",
            "LOCA2_UCSD_EC-Earth3-Veg_ssp245_mon_d03_r1i1p1f1",
            "LOCA2_UCSD_ACCESS-CM2_ssp245_mon_d03_r2i1p1f1",
        ]
        dataset = xr.Dataset(
            {"tasmax": ("sim", da.zeros(len(labels)))}, coords={"sim": labels}
        )

        result = _select_general_use_projections(dataset)

        assert list(result.sim.values) == [labels[0], labels[2]]
        with pytest.raises(ValueError, match="no General Use Projection"):
            _select_general_use_projections(dataset.isel(sim=[1, 3, 4]))

    def test_build_queries_skips_conversion_to_native_units(self):
        """Avoid the backend same-unit precipitation conversion failure."""
        selection = {
            "downscaling_method": "Statistical",
            "data_type": "Gridded",
            "approach": "Time",
            "timescale": "monthly",
            "resolution": "3 km",
            "scenario_historical": ["Historical Climate"],
            "scenario_ssp": [],
            "area_subset": "none",
            "units": "kg m-2 s-1",
            "native_units": "kg m-2 s-1",
        }

        query = _build_queries(selection, variable_ids={"LOCA2": "pr"})["LOCA2"]

        assert "convert_units" not in query.get("processes", {})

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
