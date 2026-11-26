import csv
import warnings
from importlib.resources import files
from typing import Any, Callable, Mapping

import cartopy.crs as ccrs
import cartopy.feature as cfeature
import geopandas as gpd
import matplotlib.ticker as ticker
import panel as pn
import param
from climakitae.core.constants import NON_WRF_BA_MODELS, WARMING_LEVELS
from geopandas import GeoDataFrame
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from climakitaegui.core.climate_data import ClimateDataSession

_ACTIVITIES_BY_METHOD = {
    "Dynamical": ("WRF",),
    "Statistical": ("LOCA2",),
}
# Short source IDs, such as "CESM2", for WRF models without a-priori bias adjustment.
_UNADJUSTED_WRF_SOURCES = frozenset(model.split("_")[1] for model in NON_WRF_BA_MODELS)
# Cal-Adapt General Use Projections (GUPs). The guidance names "EC-Earth";
# the Cal-Adapt download tool maps it to the catalog source "EC-Earth3".
_LOCA2_GENERAL_USE_PROJECTIONS = {
    "ACCESS-CM2": "r1i1p1f1",
    "EC-Earth3": "r1i1p1f1",
    "FGOALS-g3": "r1i1p1f1",
    "MIROC6": "r1i1p1f1",
    "MPI-ESM1-2-HR": "r3i1p1f1",
}
_GENERAL_USE_PROJECTIONS_INFO = (
    "LOCA2 uses the five Cal-Adapt General Use Projections (GUPs), one member "
    "per model. GUPs are a minimum starting set. They may not capture the full "
    "range of extremes."
)
_TABLE_IDS_BY_TIMESCALE = {"hourly": "1hr", "daily": "day", "monthly": "mon"}
_GRID_LABELS_BY_RESOLUTION = {"45 km": "d01", "9 km": "d02", "3 km": "d03"}
_EXPERIMENT_IDS_BY_SCENARIO = {
    "Historical Climate": "historical",
    "Historical Reconstruction": "reanalysis",
    "SSP 2-4.5": "ssp245",
    "SSP 3-7.0": "ssp370",
    "SSP 5-8.5": "ssp585",
}


def _build_queries(
    selections: dict,
    *,
    variable_ids: dict[str, str],
    source_options: dict[str, list[str]] | None = None,
) -> dict[str, dict]:
    """Translate GUI selections into one ClimateData query per activity.

    Parameters
    ----------
    selections : dict
        User-facing selector values.
    variable_ids : dict[str, str]
        Backend variable identifier for each selected activity.
    source_options : dict[str, list[str]], optional
        Valid model identifiers for each activity.

    Returns
    -------
    dict[str, dict]
        Query dictionaries keyed by backend activity ID.

    Raises
    ------
    ValueError
        If the selected mode or a required selection is unsupported.

    """
    method = selections.get("downscaling_method")
    try:
        activity_ids = _ACTIVITIES_BY_METHOD[method]
    except KeyError as exc:
        raise ValueError(f"Unsupported downscaling method: {method!r}") from exc

    queries = {}
    for activity_id in activity_ids:
        variable_id = variable_ids.get(activity_id)
        if not variable_id:
            raise ValueError(f"No variable is available for {activity_id}.")

        query = {
            "catalog": "cadcat",
            "activity_id": activity_id,
            "variable_id": variable_id,
        }
        if activity_id == "WRF":
            query["institution_id"] = "UCLA"

        timescale = selections.get("timescale")
        if timescale is not None:
            query["table_id"] = _TABLE_IDS_BY_TIMESCALE[timescale]

        resolution = selections.get("resolution")
        if resolution is not None:
            query["grid_label"] = _GRID_LABELS_BY_RESOLUTION[resolution]

        simulations = selections.get("simulation", [])
        if isinstance(simulations, Mapping):
            selected_sources = list(simulations.get(activity_id, []))
            valid_sources = (source_options or {}).get(activity_id)
            if valid_sources is not None:
                invalid_sources = set(selected_sources) - set(valid_sources)
                if invalid_sources:
                    raise ValueError(
                        f"Unsupported {activity_id} simulations: "
                        f"{sorted(invalid_sources)}"
                    )
        else:
            selected_sources = list(simulations)
            if source_options is not None:
                available_sources = set().union(
                    *(set(values) for values in source_options.values())
                )
                invalid_sources = set(selected_sources) - available_sources
                if invalid_sources:
                    raise ValueError(
                        f"Unsupported simulations: {sorted(invalid_sources)}"
                    )
                selected_sources = [
                    source
                    for source in selected_sources
                    if source in source_options.get(activity_id, [])
                ]
        if activity_id == "LOCA2":
            invalid_sources = set(selected_sources) - set(
                _LOCA2_GENERAL_USE_PROJECTIONS
            )
            if invalid_sources:
                raise ValueError(
                    "LOCA2 is limited to the General Use Projections. "
                    f"Unsupported models: {sorted(invalid_sources)}"
                )
            if not selected_sources:
                selected_sources = sorted(
                    source
                    for source in _LOCA2_GENERAL_USE_PROJECTIONS
                    if source_options is None
                    or source in source_options.get(activity_id, [])
                )
        if selected_sources:
            query["source_id"] = selected_sources

        processes = {}
        if selections.get("approach") == "Warming Level":
            warming_levels = selections.get("warming_level", [])
            if not warming_levels:
                raise ValueError("Select at least one warming level.")
            processes["warming_level"] = {
                "warming_levels": list(warming_levels),
                "warming_level_window": selections["warming_level_window"],
            }
            warming_level_months = selections.get("warming_level_months", [])
            if warming_level_months and len(warming_level_months) != 12:
                processes["warming_level"]["warming_level_months"] = list(
                    warming_level_months
                )
        elif selections.get("approach") == "Time":
            selected_scenarios = selections.get(
                "scenario_historical", []
            ) + selections.get("scenario_ssp", [])
            invalid_scenarios = set(selected_scenarios) - set(
                _EXPERIMENT_IDS_BY_SCENARIO
            )
            if invalid_scenarios:
                raise ValueError(
                    f"Unsupported scenario selections: {sorted(invalid_scenarios)}"
                )
            experiment_ids = [
                _EXPERIMENT_IDS_BY_SCENARIO[scenario] for scenario in selected_scenarios
            ]
            if not experiment_ids:
                raise ValueError("Select at least one historical or SSP scenario.")
            query["experiment_id"] = experiment_ids
            time_slice = selections.get("time_slice")
            if time_slice is not None:
                processes["time_slice"] = tuple(time_slice)
        else:
            raise ValueError("Select a time or warming-level approach.")

        area_subset = selections.get("area_subset", "none")
        if area_subset == "lat/lon":
            processes["clip"] = (
                tuple(selections["latitude"]),
                tuple(selections["longitude"]),
            )
        elif area_subset != "none":
            boundaries = selections.get("cached_area", [])
            if not boundaries:
                raise ValueError("Select at least one spatial boundary.")
            processes["clip"] = list(boundaries)

        units = selections.get("units")
        # climakitae 1.6.0 fails on same-unit precipitation flux conversions.
        if units and units != selections.get("native_units"):
            processes["convert_units"] = units

        if selections.get("data_type") == "Stations":
            if activity_id != "WRF":
                raise ValueError("Station correction is available for WRF only.")
            if selections.get("approach") != "Time":
                raise ValueError("Station correction does not support warming levels.")
            if variable_id != "t2" or query.get("table_id") != "1hr":
                raise ValueError(
                    "Station correction requires hourly WRF air temperature."
                )
            stations = selections.get("stations", [])
            if not stations:
                raise ValueError("Select at least one weather station.")
            processes["bias_adjust_model_to_station"] = {"stations": list(stations)}

        if processes:
            query["processes"] = processes
        queries[activity_id] = query

    return queries


def _select_general_use_projections(dataset: Any) -> Any:
    """Keep only the exact LOCA2 model and member pairs of the GUPs.

    Parameters
    ----------
    dataset : xarray.Dataset
        Lazy LOCA2 result with a ``sim`` dimension. Labels end with the member
        and have the model as the third underscore-separated part.

    Returns
    -------
    xarray.Dataset
        Lazy result restricted to General Use Projection simulations.

    Raises
    ------
    ValueError
        If the result has no ``sim`` dimension or no GUP simulation.
    """
    if "sim" not in dataset.dims:
        raise ValueError("LOCA2 results must have a 'sim' dimension.")
    projections = {
        (source.lower(), member.lower())
        for source, member in _LOCA2_GENERAL_USE_PROJECTIONS.items()
    }
    selected = []
    for label in dataset["sim"].values:
        parts = str(label).lower().split("_")
        if len(parts) >= 4 and (parts[2], parts[-1]) in projections:
            selected.append(label)
    if not selected:
        raise ValueError("ClimateData returned no General Use Projection data.")
    return dataset.sel(sim=selected)


def _add_res_to_ax(
    poly: Polygon,
    ax: Axes,
    rotation: int,
    xy: tuple[float, float],
    label: str,
    color: str = "black",
    crs: ccrs = ccrs.PlateCarree(),
):
    """Add resolution line and label to axis

    Parameters
    ----------
    poly : Polygon
        geometry to plot
    ax : Axes
        matplotlib axis
    rotation : int
        annotation rotation angle
    xy : tuple[float, float]
        longitude, latitude tuple of annotation location
    label : str
        annonation text
    color : str
        matplotlib color
    crs : ccrs
        projection

    """
    ax.add_geometries(
        [poly], crs=ccrs.PlateCarree(), edgecolor=color, facecolor="white"
    )
    ax.annotate(
        label,
        xy=xy,
        rotation=rotation,
        color="black",
        xycoords=crs._as_mpl_transform(ax),
    )


_BOUNDARY_ACCESSORS = {
    "states": "get_states",
    "CA counties": "get_counties",
    "CA watersheds": "get_watersheds",
    "CA Electric Load Serving Entities (IOU & POU)": "get_utilities",
    "CA Electricity Demand Forecast Zones": "get_forecast_zones",
    "CA Electric Balancing Authority Areas": "get_electric_balancing_areas",
}


def _get_subarea_geometry(
    area_subset: str,
    cached_area: list[str],
    latitude: tuple[float, float],
    longitude: tuple[float, float],
    boundaries: Any,
) -> GeoDataFrame:
    """Return selected geometry through the public boundary accessors."""
    if area_subset == "lat/lon":
        geometry = box(longitude[0], latitude[0], longitude[1], latitude[1])
    elif area_subset == "none":
        geometry = box(-150, -88, 8, 66)
    elif not cached_area:
        return gpd.GeoDataFrame(geometry=[], crs="EPSG:4326")
    else:
        try:
            accessor = getattr(boundaries, _BOUNDARY_ACCESSORS[area_subset])
        except KeyError as exc:
            raise ValueError(f"Unsupported boundary category: {area_subset!r}") from exc
        geometries = []
        for area in cached_area:
            selected = accessor(area).to_crs("EPSG:4326")
            geometries.extend(selected.geometry.tolist())
        geometry = unary_union(geometries)

    return gpd.GeoDataFrame({"geometry": [geometry]}, crs="EPSG:4326")


def _create_dataset_factory() -> Any:
    """Create the public factory used for option lookup."""
    from climakitae.new_core.dataset_factory import DatasetFactory

    return DatasetFactory()


def _create_data_catalog() -> Any:
    """Create the public catalog used for boundary and station geometry."""
    from climakitae.new_core.data_access.data_access import DataCatalog

    return DataCatalog()


def _load_variable_descriptions() -> list[dict[str, str]]:
    """Load variable labels and metadata from the installed backend package."""
    resource = files("climakitae").joinpath("data", "variable_descriptions.csv")
    with resource.open("r", encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def _map_view(
    selections: Any,
    stations_gdf: GeoDataFrame,
    boundaries: Any,
) -> pn.pane:
    """View the current location selections on a map
    Updates dynamically

    Parameters
    ----------
    selections : ClimateDataSelection
        User data selections
    stations_gdf : GeoDataFrame
        GeoDataFrame with station coordinates
    boundaries : object
        Public boundary accessors from the backend catalog.

    Returns
    -------
    mpl_pane : pn.pane

    """

    _wrf_bb = {
        "45 km": Polygon(
            [
                (-123.52125549316406, 9.475631713867188),
                (-156.8231658935547, 35.449039459228516),
                (-102.43182373046875, 67.32866668701172),
                (-84.18701171875, 26.643436431884766),
            ]
        ),
        "9 km": Polygon(
            [
                (-116.69509887695312, 22.267112731933594),
                (-138.42117309570312, 43.23344802856445),
                (-110.90779113769531, 57.5806770324707),
                (-94.9368896484375, 31.627288818359375),
            ]
        ),
        "3 km": Polygon(
            [
                (-117.80029, 29.978943),
                (-127.95593, 40.654625),
                (-120.79376, 44.8999),
                (-111.23247, 33.452168),
            ]
        ),
    }

    fig0 = Figure(figsize=(2.25, 2.25))
    proj = ccrs.Orthographic(-118, 40)
    crs_proj4 = proj.proj4_init  # used below
    xy = ccrs.PlateCarree()
    ax = fig0.add_subplot(111, projection=proj)
    mpl_pane = pn.pane.Matplotlib(fig0, dpi=120)

    # Get geometry of selected location
    subarea_gpd = _get_subarea_geometry(
        selections.area_subset,
        selections.cached_area,
        selections.latitude,
        selections.longitude,
        boundaries,
    )
    # Set plot extent
    ca_extent = [-125, -114, 31, 43]  # Zoom in on CA
    us_extent = [
        -130,
        -100,
        25,
        50,
    ]  # Western USA + a lil bit of baja (viva mexico)
    na_extent = [-150, -88, 8, 66]  # North America extent (largest extent)
    if selections.area_subset == "lat/lon":
        extent = na_extent  # default
        # Dynamically update extent depending on borders of lat/lon selection
        for extent_i in [ca_extent, us_extent, na_extent]:
            # Construct a polygon from the extent
            geom_extent = Polygon(
                box(extent_i[0], extent_i[2], extent_i[1], extent_i[3])
            )
            # Check if user selections for lat/lon are contained in the extent
            if geom_extent.contains(subarea_gpd.geometry.values[0]):
                # If so, set the extent to the smallest extent possible
                # Such that the lat/lon selection is contained within the map's boundaries
                extent = extent_i
                break
    elif (selections.resolution == "3 km") or selections.area_subset.startswith("CA "):
        extent = ca_extent
    elif (selections.resolution == "9 km") or (selections.area_subset == "states"):
        extent = us_extent
    elif selections.area_subset == "none":
        extent = na_extent
    else:  # Default for all other selections
        extent = ca_extent
    ax.set_extent(extent, crs=xy)

    # Set size of markers for stations depending on map boundaries
    match extent:
        case _ if extent == ca_extent:
            scatter_size = 4.5
        case _ if extent == us_extent:
            scatter_size = 2.5
        case _ if extent == na_extent:
            scatter_size = 1.5
        case _:
            raise ValueError("extent not set correctly")

    match selections.resolution:
        case "45 km":
            _add_res_to_ax(
                poly=_wrf_bb["45 km"],
                ax=ax,
                color="green",
                rotation=28,
                xy=(-154, 33.8),
                label="45 km",
            )
        case "9 km":
            _add_res_to_ax(
                poly=_wrf_bb["9 km"],
                ax=ax,
                color="red",
                rotation=32,
                xy=(-134, 42),
                label="9 km",
            )
        case "3 km":
            _add_res_to_ax(
                poly=_wrf_bb["3 km"],
                ax=ax,
                color="darkorange",
                rotation=32,
                xy=(-127, 40),
                label="3 km",
            )
        case _:
            raise ValueError('resolution needs to be "45 km", "9 km", "3 km"')

    # Add user-selected geometries
    match selections.area_subset:
        case "lat/lon":
            ax.add_geometries(
                subarea_gpd["geometry"].values,
                crs=ccrs.PlateCarree(),
                edgecolor="b",
                facecolor="None",
            )
        case selections.area_subset if (
            selections.area_subset != "none" and not subarea_gpd.geometry.is_empty.all()
        ):
            subarea_gpd.to_crs(crs_proj4).plot(ax=ax, color="deepskyblue", zorder=2)
            mpl_pane.param.trigger("object")

    # Overlay the weather stations as points on the map
    if selections.data_type == "Stations" and selections.stations:
        # Subset the stations gpd to get just the user's selected stations
        # We need the stations gpd because it has the coordinates, which will be used to make the plot
        stations_selection_gdf = stations_gdf.loc[
            stations_gdf["station"].isin(selections.stations)
        ]
        stations_selection_gdf = stations_selection_gdf.to_crs(
            crs_proj4
        )  # Convert to map projection
        ax.scatter(
            stations_selection_gdf.LON_X.values,
            stations_selection_gdf.LAT_Y.values,
            transform=ccrs.PlateCarree(),
            zorder=15,
            color="black",
            s=scatter_size,  # Scatter size is dependent on extent of map
        )

    # Add state lines, international borders, and coastline
    ax.add_feature(cfeature.STATES, linewidth=0.5, edgecolor="gray")
    ax.add_feature(cfeature.COASTLINE, linewidth=0.5, edgecolor="darkgray")
    ax.add_feature(cfeature.BORDERS, edgecolor="darkgray")
    return mpl_pane


class ClimateDataSelection(param.Parameterized):
    """Store GUI selections and persistent ClimateData queries."""

    area_subset = param.Selector(
        default="none",
        objects=[
            "none",
            "lat/lon",
            "states",
            "CA counties",
            "CA watersheds",
            "CA Electric Load Serving Entities (IOU & POU)",
            "CA Electricity Demand Forecast Zones",
            "CA Electric Balancing Authority Areas",
        ],
    )
    cached_area = param.ListSelector(default=[], objects=[])
    latitude = param.Range(default=(32.5, 42), bounds=(10, 67))
    longitude = param.Range(default=(-125.5, -114), bounds=(-156.82317, -84.18701))
    variable_type = param.Selector(
        default="Variable", objects=["Variable", "Derived Index"]
    )
    time_slice = param.Range(default=(1980, 2015), bounds=(1950, 2100))
    resolution = param.Selector(default="9 km", objects=["3 km", "9 km", "45 km"])
    timescale = param.Selector(
        default="monthly", objects=["daily", "monthly", "hourly"]
    )
    scenario_historical = param.ListSelector(
        default=["Historical Climate"],
        objects=["Historical Climate", "Historical Reconstruction"],
    )
    area_average = param.Selector(default="No", objects=["Yes", "No"])
    downscaling_method = param.Selector(
        default="Dynamical",
        objects=["Dynamical", "Statistical"],
    )
    data_type = param.Selector(default="Gridded", objects=["Gridded", "Stations"])
    stations = param.ListSelector(default=[], objects=[])
    _station_data_info = param.String(default="")
    enable_hidden_vars = param.Boolean(default=False)
    approach = param.Selector(default="Time", objects=["Time", "Warming Level"])
    scenario_ssp = param.ListSelector(default=[], objects=[])
    simulation = param.ListSelector(default=[], objects=[])
    variable = param.Selector(default=None, objects=[], allow_None=True)
    units = param.Selector(default=None, objects=[], allow_None=True)
    extended_description = param.String(default="")
    variable_id = param.List(default=[])
    warming_level = param.ListSelector(default=[1.0], objects=WARMING_LEVELS)
    warming_level_window = param.Integer(default=15, bounds=(5, 25))
    warming_level_months = param.List(default=list(range(1, 13)))
    _data_warning = param.String(default="")
    _projection_info = param.String(default="")

    historical_climate_range_wrf = (1980, 2015)
    historical_climate_range_loca = (1950, 2015)
    historical_reconstruction_range = (1950, 2022)
    ssp_range = (2015, 2100)
    _info_about_station_data = (
        "WRF data bias-corrected to historical HDP station observations."
    )

    def __init__(
        self,
        *,
        session_factory: Callable[[str], ClimateDataSession] | None = None,
        option_factory: Any = None,
        data_catalog: Any = None,
        variable_descriptions: list[dict[str, str]] | None = None,
        **params: Any,
    ) -> None:
        """Create a selector with public backend options and isolated query state."""
        super().__init__(**params)
        self._session_factory = session_factory
        self._option_factory = (
            option_factory if option_factory is not None else _create_dataset_factory()
        )
        self._data_catalog = (
            data_catalog if data_catalog is not None else _create_data_catalog()
        )
        self._geographies = self._data_catalog.boundaries
        self._stations_gdf = self._data_catalog["stations"]
        self._variable_descriptions = (
            variable_descriptions
            if variable_descriptions is not None
            else _load_variable_descriptions()
        )
        self._activity_sessions: dict[str, ClimateDataSession] = {}
        self.variable_ids_by_activity: dict[str, str] = {}
        self._source_options_by_activity: dict[str, list[str]] = {}
        self._refreshing = False
        self._boundary_category = None
        self.param.watch(
            self._selection_changed,
            [
                "area_subset",
                "cached_area",
                "latitude",
                "longitude",
                "variable_type",
                "time_slice",
                "resolution",
                "timescale",
                "scenario_historical",
                "scenario_ssp",
                "downscaling_method",
                "data_type",
                "stations",
                "enable_hidden_vars",
                "approach",
                "simulation",
                "variable",
                "units",
                "warming_level",
                "warming_level_window",
                "warming_level_months",
            ],
        )
        self._refresh_options(initial=True)

    def _backend_options(self, field: str, query: Mapping[str, Any]) -> list[str]:
        """Return catalog options, including registered derived variables."""
        options = self._option_factory.get_catalog_options(field, query=dict(query))
        if field == "variable_id":
            activity_id = query.get("activity_id")
            table_id = query.get("table_id")
            timescale = {
                value: key for key, value in _TABLE_IDS_BY_TIMESCALE.items()
            }.get(table_id)
            for row in self._variable_descriptions:
                if (
                    row["downscaling_method"]
                    == ("Dynamical" if activity_id == "WRF" else "Statistical")
                    and timescale in row["timescale"].split(", ")
                    and (
                        "_derived" in row["variable_id"]
                        or "index" in row["variable_id"]
                    )
                ):
                    options.append(row["variable_id"])
        return sorted(set(options))

    def _get_activity_session(self, activity_id: str) -> ClimateDataSession:
        """Return the persistent query session for one selected activity."""
        if activity_id not in self._activity_sessions:
            if self._session_factory is None:
                session = ClimateDataSession(option_provider=self._backend_options)
            else:
                session = self._session_factory(activity_id)
            self._activity_sessions[activity_id] = session
        return self._activity_sessions[activity_id]

    @staticmethod
    def _replace_query(session: ClimateDataSession, query: Mapping[str, Any]) -> None:
        """Replace one activity's complete query through the public adapter."""
        for field in tuple(session.selection):
            session.clear_selection(field)
        if query:
            session.set_selections(query)

    def _selected_activity_ids(self) -> tuple[str, ...]:
        """Return the backend activities selected by the downscaling control."""
        return _ACTIVITIES_BY_METHOD[self.downscaling_method]

    def _selection_changed(self, event: param.parameterized.Event) -> None:
        """Refresh dependent controls when the user changes a selection."""
        if self._refreshing:
            return
        self._refresh_options()

    def _refresh_options(self, *, initial: bool = False) -> None:
        """Refresh backend options and synchronize each persistent query."""
        self._refreshing = True
        self._option_warning = ""
        try:
            self._refresh_data_type_options()
            activities = self._selected_activity_ids()
            for activity_id, session in self._activity_sessions.items():
                if activity_id not in activities:
                    session.cancel()
            self._source_options_by_activity = {}
            metadata_by_activity = {}
            for activity_id in activities:
                session = self._get_activity_session(activity_id)
                query = {
                    "catalog": "cadcat",
                    "activity_id": activity_id,
                    "table_id": _TABLE_IDS_BY_TIMESCALE[self.timescale],
                    "grid_label": _GRID_LABELS_BY_RESOLUTION[self.resolution],
                }
                if activity_id == "WRF":
                    query["institution_id"] = "UCLA"
                self._replace_query(session, query)
                variable_options = set(session.options("variable_id"))
                metadata_by_activity[activity_id] = [
                    row
                    for row in self._variable_descriptions
                    if row["variable_id"] in variable_options
                    and row["downscaling_method"]
                    == ("Dynamical" if activity_id == "WRF" else "Statistical")
                    and self.timescale in row["timescale"].split(", ")
                    and (self.enable_hidden_vars or row["show"].lower() == "true")
                    and (
                        "index" in row["variable_id"]
                        if self.variable_type == "Derived Index"
                        else "index" not in row["variable_id"]
                    )
                ]

            display_names = [
                row["display_name"] for row in metadata_by_activity[activities[0]]
            ]
            for activity_id in activities[1:]:
                available_names = {
                    row["display_name"] for row in metadata_by_activity[activity_id]
                }
                display_names = [
                    name for name in display_names if name in available_names
                ]
            variable_options = list(dict.fromkeys(display_names))
            previous_variable = self.variable
            self.param.variable.objects = variable_options
            if previous_variable in variable_options:
                selected_variable = previous_variable
            elif initial and self.default_variable in variable_options:
                selected_variable = self.default_variable
            elif initial and variable_options:
                selected_variable = variable_options[0]
            else:
                selected_variable = None
                if previous_variable is not None:
                    self._option_warning = (
                        "The selected variable is not available for these choices."
                    )
            self.variable = selected_variable

            selected_rows = {}
            if selected_variable is not None:
                for activity_id in activities:
                    rows = [
                        row
                        for row in metadata_by_activity[activity_id]
                        if row["display_name"] == selected_variable
                    ]
                    if not rows:
                        raise ValueError(
                            f"No variable metadata is available for {activity_id}."
                        )
                    selected_rows[activity_id] = rows[0]
            self.variable_ids_by_activity = {
                activity_id: row["variable_id"]
                for activity_id, row in selected_rows.items()
            }
            self.variable_id = list(self.variable_ids_by_activity.values())
            if selected_rows:
                first_row = next(iter(selected_rows.values()))
                native_units = {row["unit"] for row in selected_rows.values()}
                if len(native_units) != 1:
                    raise ValueError(
                        "The selected variable has different native units across activities."
                    )
                self._native_units = first_row["unit"]
                self.extended_description = first_row["extended_description"]
                from climakitae.util.unit_conversions import (
                    get_unit_conversion_options,
                )

                conversion_options = get_unit_conversion_options()
                per_activity_units = [
                    conversion_options.get(row["unit"], [row["unit"]])
                    for row in selected_rows.values()
                ]
                unit_options = [
                    unit
                    for unit in per_activity_units[0]
                    if all(unit in options for options in per_activity_units[1:])
                ]
                if not unit_options:
                    raise ValueError(
                        "The selected variable has no shared unit across activities."
                    )
                self.param.units.objects = unit_options
                if self.units not in unit_options:
                    self.units = first_row["unit"]
                self.colormap = first_row["colormap"]

            self._update_boundary_options()
            self._update_station_options()
            self._refresh_scenario_options(initial=initial)
            for activity_id in activities:
                session = self._activity_sessions[activity_id]
                source_options = session.options("source_id")
                if activity_id == "WRF":
                    source_options = [
                        source
                        for source in source_options
                        if source not in _UNADJUSTED_WRF_SOURCES
                    ]
                elif activity_id == "LOCA2":
                    source_options = [
                        source
                        for source in source_options
                        if source in _LOCA2_GENERAL_USE_PROJECTIONS
                    ]
                self._source_options_by_activity[activity_id] = source_options
            self._projection_info = (
                _GENERAL_USE_PROJECTIONS_INFO if "LOCA2" in activities else ""
            )
            model_options = sorted(
                set().union(*map(set, self._source_options_by_activity.values()))
            )
            previous_models = list(self.simulation)
            self.param.simulation.objects = model_options
            invalid_models = set(previous_models) - set(model_options)
            self.simulation = [
                model for model in previous_models if model in model_options
            ]
            if invalid_models:
                self._option_warning = (
                    "Unavailable model selections were cleared: "
                    + ", ".join(sorted(invalid_models))
                    + "."
                )
            self._update_data_warning()
            try:
                self._sync_session_queries()
            except ValueError as exc:
                self._data_warning = str(exc)
        finally:
            self._refreshing = False

    @property
    def default_variable(self) -> str:
        """Return the initial display variable."""
        return "Air Temperature at 2m"

    def _refresh_data_type_options(self) -> None:
        """Limit combinations to workflows supported by the backend."""
        if (
            self.downscaling_method != "Dynamical"
            or self.variable_type == "Derived Index"
            or self.approach == "Warming Level"
        ):
            self.param.data_type.objects = ["Gridded"]
            self.data_type = "Gridded"
        else:
            self.param.data_type.objects = ["Gridded", "Stations"]
        if self.data_type == "Stations":
            self.param.downscaling_method.objects = ["Dynamical"]
            self.downscaling_method = "Dynamical"
            self.param.approach.objects = ["Time"]
            self.approach = "Time"
            self.param.timescale.objects = ["hourly"]
            self.timescale = "hourly"
            self.param.resolution.objects = ["3 km", "9 km"]
            if self.resolution == "45 km":
                self.resolution = "3 km"
        else:
            self.param.downscaling_method.objects = ["Dynamical", "Statistical"]
            self.param.approach.objects = ["Time", "Warming Level"]
            if self.downscaling_method == "Statistical":
                self.param.timescale.objects = ["daily", "monthly"]
                self.param.resolution.objects = ["3 km"]
                self.timescale = (
                    "daily" if self.timescale == "hourly" else self.timescale
                )
                self.resolution = "3 km"
            else:
                self.param.timescale.objects = ["hourly", "daily", "monthly"]
                self.param.resolution.objects = ["3 km", "9 km", "45 km"]
        indices_available = (
            self.downscaling_method == "Dynamical"
            and self.timescale != "monthly"
            and self.data_type == "Gridded"
        )
        self.param.variable_type.objects = (
            ["Variable", "Derived Index"] if indices_available else ["Variable"]
        )
        if not indices_available:
            self.variable_type = "Variable"

    def _boundary_categories(self) -> list[str]:
        """Return supported boundary categories from the public catalog."""
        return [
            category
            for category in self._option_factory.get_boundaries()
            if category == "none"
            or category == "lat/lon"
            or category in _BOUNDARY_ACCESSORS
        ]

    def _update_boundary_options(self) -> None:
        """Refresh the selected boundary category and name options."""
        previous_areas = list(self.cached_area)
        categories = self._boundary_categories()
        self.param.area_subset.objects = categories
        if self.area_subset not in categories:
            self.area_subset = "none"
        category_changed = self.area_subset != self._boundary_category
        self._boundary_category = self.area_subset
        if self.area_subset in ("none", "lat/lon"):
            self.param.cached_area.objects = []
            self.cached_area = []
            return
        options = self._option_factory.get_boundaries(self.area_subset)
        self.param.cached_area.objects = options
        valid = [area for area in previous_areas if area in options]
        self.cached_area = (valid or options[:1]) if category_changed else valid

    def _update_station_options(self) -> None:
        """Filter station choices to the selected geographic area."""
        if self.data_type != "Stations":
            self.param.stations.objects = []
            self.stations = []
            return
        geometry = _get_subarea_geometry(
            self.area_subset,
            self.cached_area,
            self.latitude,
            self.longitude,
            self._geographies,
        ).geometry
        if len(geometry) == 0:
            station_options = []
        else:
            region = unary_union(geometry.tolist())
            station_options = sorted(
                self._stations_gdf.loc[
                    self._stations_gdf.geometry.intersects(region), "station"
                ].tolist()
            )
        previous_stations = list(self.stations)
        self.param.stations.objects = station_options
        valid = [station for station in previous_stations if station in station_options]
        self.stations = valid or station_options

    def _refresh_scenario_options(self, *, initial: bool) -> None:
        """Expose only experiments shared by every selected activity."""
        previous_historical = list(self.scenario_historical)
        previous_ssp = list(self.scenario_ssp)
        activities = self._selected_activity_ids()
        experiment_options = [
            set(self._activity_sessions[activity].options("experiment_id"))
            for activity in activities
        ]
        shared_options = set.intersection(*experiment_options)
        historical = [
            label
            for label, experiment in _EXPERIMENT_IDS_BY_SCENARIO.items()
            if experiment in shared_options and "SSP" not in label
        ]
        future = [
            label
            for label, experiment in _EXPERIMENT_IDS_BY_SCENARIO.items()
            if experiment in shared_options and "SSP" in label
        ]
        self.param.scenario_historical.objects = historical
        self.param.scenario_ssp.objects = future
        if self.approach == "Warming Level":
            self.scenario_historical = []
            self.scenario_ssp = []
        else:
            valid_historical = [
                value for value in previous_historical if value in historical
            ]
            valid_ssp = [value for value in previous_ssp if value in future]
            if initial:
                valid_historical = (
                    ["Historical Climate"]
                    if "Historical Climate" in historical
                    else historical[:1]
                )
            self.scenario_historical = valid_historical
            self.scenario_ssp = valid_ssp
            if len(valid_historical) != len(previous_historical) or len(
                valid_ssp
            ) != len(previous_ssp):
                self._option_warning = "Unavailable scenario selections were cleared."

    def _selection_dict(self) -> dict[str, Any]:
        """Return display selections for query translation."""
        return {
            "downscaling_method": self.downscaling_method,
            "data_type": self.data_type,
            "approach": self.approach,
            "timescale": self.timescale,
            "resolution": self.resolution,
            "scenario_historical": list(self.scenario_historical),
            "scenario_ssp": list(self.scenario_ssp),
            "time_slice": self.time_slice,
            "area_subset": self.area_subset,
            "cached_area": list(self.cached_area),
            "latitude": self.latitude,
            "longitude": self.longitude,
            "units": self.units,
            "native_units": getattr(self, "_native_units", None),
            "stations": list(self.stations),
            "simulation": list(self.simulation),
            "warming_level": list(self.warming_level),
            "warming_level_window": self.warming_level_window,
            "warming_level_months": list(self.warming_level_months),
        }

    def _sync_session_queries(self) -> dict[str, dict[str, Any]]:
        """Translate current selections and replace each persistent query."""
        if not self.variable_ids_by_activity:
            return {}
        if (
            self.approach == "Time"
            and "Historical Reconstruction" in self.scenario_historical
            and self.scenario_ssp
        ):
            raise ValueError(
                "Historical Reconstruction is not available with SSP data."
            )
        queries = _build_queries(
            self._selection_dict(),
            variable_ids=self.variable_ids_by_activity,
            source_options=self._source_options_by_activity,
        )
        for activity_id, query in queries.items():
            self._replace_query(self._activity_sessions[activity_id], query)
        return queries

    def retrieve(self) -> Any:
        """Retrieve the current selection synchronously for notebook use.

        Returns
        -------
        xarray.Dataset or dict[str, xarray.Dataset]
            Lazy data for one selected activity or a named mapping for multiple
            activities.
        """
        queries = self._sync_session_queries()
        if not queries:
            raise ValueError("Select an available variable before retrieval.")
        results = {
            activity_id: self._activity_sessions[activity_id].retrieve()
            for activity_id in queries
        }
        results = {
            activity_id: self._restrict_projections(activity_id, dataset)
            for activity_id, dataset in results.items()
        }
        if self.area_average == "Yes" and self.data_type == "Gridded":
            from climakitae.util.utils import area_average

            results = {
                activity_id: area_average(dataset)
                for activity_id, dataset in results.items()
            }
        if len(results) == 1:
            return next(iter(results.values()))
        return results

    def submit(self) -> dict[str, str]:
        """Submit retrieval jobs without blocking a Panel callback."""
        queries = self._sync_session_queries()
        if not queries:
            raise ValueError("Select an available variable before retrieval.")
        job_ids = {}
        try:
            for activity_id in queries:
                job_ids[activity_id] = self._activity_sessions[activity_id].submit()
        except Exception:
            for activity_id in job_ids:
                self._activity_sessions[activity_id].cancel()
            raise
        return job_ids

    def cancel(self) -> dict[str, bool]:
        """Request cancellation for every active activity job."""
        return {
            activity_id: session.cancel()
            for activity_id, session in self._activity_sessions.items()
        }

    def close(self) -> None:
        """Close every activity session owned by this selection."""
        for session in self._activity_sessions.values():
            session.close()

    @property
    def retrieval_status(self) -> str:
        """Return the aggregate status of the current selection retrieval."""
        sessions = list(self._activity_sessions.items())
        if any(session.status in {"running", "cancelling"} for _, session in sessions):
            return "running"

        selected_sessions = [
            self._activity_sessions[activity_id]
            for activity_id in self._selected_activity_ids()
            if activity_id in self._activity_sessions
        ]
        if any(session.status == "failed" for session in selected_sessions):
            return "failed"
        if any(session.status == "cancelled" for session in selected_sessions):
            return "cancelled"
        if any(session.result_is_stale for session in selected_sessions):
            return "stale"
        if selected_sessions and all(
            session.status == "succeeded" for session in selected_sessions
        ):
            return "succeeded"
        return "idle"

    @property
    def retrieval_error(self) -> str:
        """Return errors for the currently selected activity sessions."""
        return "; ".join(
            session.error
            for activity_id in self._selected_activity_ids()
            if (session := self._activity_sessions.get(activity_id)) is not None
            and session.error
        )

    @property
    def retrieval_message(self) -> str:
        """Return the latest message for the currently selected activities."""
        return "; ".join(
            session.message
            for activity_id in self._selected_activity_ids()
            if (session := self._activity_sessions.get(activity_id)) is not None
            and session.message
        )

    @staticmethod
    def _restrict_projections(activity_id: str, dataset: Any) -> Any:
        """Apply the default LOCA2 projection set to one activity result."""
        if activity_id == "LOCA2":
            return _select_general_use_projections(dataset)
        return dataset

    @property
    def results(self) -> dict[str, Any]:
        """Return available per-activity results, including stale results."""
        return {
            activity_id: self._restrict_projections(
                activity_id, self._activity_sessions[activity_id].result
            )
            for activity_id in self._selected_activity_ids()
            if activity_id in self._activity_sessions
            and self._activity_sessions[activity_id].result is not None
        }

    @property
    def result_is_stale(self) -> bool:
        """Return whether any selected activity result is stale."""
        return any(
            self._activity_sessions[activity_id].result_is_stale
            for activity_id in self._selected_activity_ids()
            if activity_id in self._activity_sessions
        )

    def _update_data_warning(self) -> None:
        """Report unsupported time and scenario combinations."""
        if self.approach == "Warming Level":
            self._data_warning = self._option_warning
            return
        if (
            "Historical Reconstruction" in self.scenario_historical
            and self.scenario_ssp
        ):
            self._data_warning = (
                "Historical Reconstruction is not available with SSP data."
            )
            return
        if not self.scenario_historical and not self.scenario_ssp:
            self._data_warning = "Select at least one historical or SSP scenario."
            return
        if self.scenario_ssp:
            lower = (
                self.historical_climate_range_wrf[0]
                if "Historical Climate" in self.scenario_historical
                else self.ssp_range[0]
            )
            upper = self.ssp_range[1]
        elif "Historical Reconstruction" in self.scenario_historical:
            lower, upper = self.historical_reconstruction_range
        else:
            lower, upper = {
                "Dynamical": self.historical_climate_range_wrf,
                "Statistical": self.historical_climate_range_loca,
            }[self.downscaling_method]
        if self.time_slice[0] < lower or self.time_slice[1] > upper:
            self._data_warning = f"The selected time range is outside the available years {lower}-{upper}."
            return
        self._data_warning = self._option_warning

    @param.depends(
        "time_slice",
        "scenario_ssp",
        "scenario_historical",
        "downscaling_method",
        "approach",
        watch=False,
    )
    def scenario_view(self) -> pn.pane:
        """Displays a timeline to help the user visualize the time ranges
        available, and the subset of time slice selected.

        """

        fig0 = Figure(figsize=(2, 2))

        if (
            self.scenario_historical == ["n/a"]
            or self.scenario_ssp == ["n/a"]
            or self.approach == "Warming Level"
        ):
            mpl_pane = pn.pane.Matplotlib(fig0, dpi=120)

        else:
            # Set time range of historical data
            match self.downscaling_method:
                case "Dynamical":
                    historical_climate_range = self.historical_climate_range_wrf
                case "Statistical":
                    historical_climate_range = self.historical_climate_range_loca
                case _:
                    raise ValueError(
                        'downscaling_method needs to be "Dynamical" or "Statistical"'
                    )
            historical_central_year = sum(historical_climate_range) / 2
            historical_x_width = historical_central_year - historical_climate_range[0]

            ax = fig0.add_subplot(111)
            ax.spines["right"].set_color("none")
            ax.spines["left"].set_color("none")
            ax.yaxis.set_major_locator(ticker.NullLocator())
            ax.spines["top"].set_color("none")
            ax.xaxis.set_ticks_position("bottom")
            ax.set_xlim(1950, 2100)
            ax.set_ylim(0, 1)
            ax.tick_params(labelsize=11)
            ax.xaxis.set_major_locator(ticker.AutoLocator())
            ax.xaxis.set_minor_locator(ticker.AutoMinorLocator())
            mpl_pane = pn.pane.Matplotlib(fig0, dpi=120)

            y_offset = 0.15
            if (self.scenario_ssp is not None) and (
                self.scenario_historical is not None
            ):
                for scen in self.scenario_ssp + self.scenario_historical:
                    if any("SSP" in one for one in self.scenario_ssp):
                        if scen in [
                            "Historical Climate",
                            "Historical Reconstruction",
                        ]:
                            continue

                    if scen == "Historical Reconstruction":
                        color = "darkblue"
                        if "Historical Climate" in self.scenario_historical:
                            center = historical_central_year
                            x_width = historical_x_width
                            ax.annotate(
                                "Reconstruction",
                                xy=(1967 - 6, y_offset + 0.06),
                                fontsize=9,
                            )
                        else:
                            center = 1986  # 1950-2022
                            x_width = 36
                            ax.annotate(
                                "Reconstruction",
                                xy=(1955 - 6, y_offset + 0.06),
                                fontsize=9,
                            )

                    elif scen == "Historical Climate":
                        color = "c"
                        center = historical_central_year
                        x_width = historical_x_width
                        ax.annotate(
                            "Historical",
                            xy=(historical_climate_range[0] - 6, y_offset + 0.06),
                            fontsize=9,
                        )

                    elif "SSP" in scen:
                        center = 2057.5  # 2015-2100
                        x_width = 42.5
                        scenario_label = scen[:10]
                        if "2-4.5" in scen:
                            color = "#f69320"
                        elif "3-7.0" in scen:
                            color = "#df0000"
                        elif "5-8.5" in scen:
                            color = "#980002"
                        if "Historical Climate" in self.scenario_historical:
                            ax.errorbar(
                                x=historical_central_year,
                                y=y_offset,
                                xerr=historical_x_width,
                                linewidth=8,
                                color="c",
                            )
                            ax.annotate(
                                "Historical",
                                xy=(historical_climate_range[0] - 6, y_offset + 0.06),
                                fontsize=9,
                            )

                        ax.annotate(scen[:10], xy=(2035, y_offset + 0.06), fontsize=9)

                    ax.errorbar(
                        x=center, y=y_offset, xerr=x_width, linewidth=8, color=color
                    )

                    y_offset += 0.28

            ax.fill_betweenx(
                [0, 1],
                self.time_slice[0],
                self.time_slice[1],
                alpha=0.8,
                facecolor="lightgrey",
            )
        return mpl_pane

    @param.depends(
        "downscaling_method",
        "resolution",
        "latitude",
        "longitude",
        "area_subset",
        "cached_area",
        "data_type",
        "stations",
        watch=False,
    )
    def map_view(self) -> pn.pane:
        """Create a map of the location selections"""
        return _map_view(
            selections=self,
            stations_gdf=self._stations_gdf,
            boundaries=self._geographies,
        )


class Select(ClimateDataSelection):
    """Display warming selections with optional advanced time-based controls.

    Parameters
    ----------
    advanced : bool, optional
        Show approach and time-based controls. Defaults to False.
    **params
        Initial climate selections. Use ClimateDataSelection for programmatic
        station and coordinate-box queries.
    """

    advanced = param.Boolean(default=False, label="Advanced options")
    data_type = param.Selector(default="Gridded", objects=["Gridded"])
    warming_level = param.ListSelector(default=[0.8], objects=WARMING_LEVELS)

    def __init__(self, **params: Any) -> None:
        """Start in warming mode unless a time-based GUI is requested."""
        if params.get("area_subset") == "lat/lon":
            raise ValueError(
                "Coordinate boxes are programmatic only; use ClimateDataSelection."
            )
        params.setdefault(
            "approach", "Time" if params.get("advanced", False) else "Warming Level"
        )
        if params["approach"] == "Time":
            params["advanced"] = True
        super().__init__(**params)

    def _refresh_data_type_options(self) -> None:
        """Keep GUI selections gridded without changing programmatic queries."""
        super()._refresh_data_type_options()
        self.param.data_type.objects = ["Gridded"]

    def _boundary_categories(self) -> list[str]:
        """Expose named boundaries without coordinate-box GUI controls."""
        return [
            category
            for category in super()._boundary_categories()
            if category != "lat/lon"
        ]

    @param.depends("advanced", watch=True)
    def _update_default_approach(self) -> None:
        """Return to warming selections when advanced controls are closed."""
        if not self.advanced:
            self.approach = "Warming Level"

    @param.depends("approach", watch=True)
    def _update_advanced_view(self) -> None:
        """Reveal advanced controls for programmatic time-based selections."""
        if self.approach == "Time":
            self.advanced = True

    dataset: Any = None
    data: Any = None

    def retrieve_selected_data(self) -> Any:
        """Retrieve the selection and store the Dataset and selected variable.

        Returns
        -------
        xarray.Dataset
            The retrieved Dataset. ``self.data`` holds the selected variable.
        """
        dataset = self.retrieve()
        variable_id = next(iter(self.variable_ids_by_activity.values()))
        self.dataset = dataset
        self.data = dataset[variable_id]
        return dataset

    def show(self, retrieve_button: bool = True) -> pn.Column:
        """Return the shared reactive notebook and browser selection form.

        Parameters
        ----------
        retrieve_button : bool, optional
            Add a synchronous notebook retrieval button. Defaults to True.

        Returns
        -------
        pn.Column
        """
        form = _display_select(self)
        if retrieve_button:
            form.extend(_retrieve_controls(self))
        return form


def _retrieve_controls(selection: Select) -> list[pn.viewable.Viewable]:
    """Build a notebook retrieval button with status and Dataset output.

    Parameters
    ----------
    selection : Select
        Selection that receives ``dataset`` and ``data`` after retrieval.

    Returns
    -------
    list[pn.viewable.Viewable]
        The button, status text, and output area.
    """
    button = pn.widgets.Button(name="Retrieve data", button_type="primary")
    status = pn.pane.Markdown("")
    output = pn.Column()

    def run_retrieval(_: Any) -> None:
        """Retrieve data synchronously and display the Dataset or the error."""
        button.disabled = True
        status.object = "Retrieving data. This can take several minutes."
        output.objects = []
        try:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                dataset = selection.retrieve_selected_data()
        except Exception as error:
            status.object = f"Retrieval failed: {error}"
            return
        finally:
            button.disabled = False
        messages = list(dict.fromkeys(str(item.message).strip() for item in caught))
        status.object = (
            "Retrieval complete. Use `selection.dataset` and `selection.data`."
        )
        if messages:
            status.object += "\n\n**Warnings:**\n\n" + "\n".join(
                f"- {message}" for message in messages
            )
        output.objects = [
            pn.pane.HTML(dataset._repr_html_(), sizing_mode="stretch_width")
        ]

    button.on_click(run_retrieval)
    return [button, status, output]


def _selections_param_to_panel(self) -> dict:
    """For the Select object, get parameters and parameter
    descriptions formatted as panel widgets

    Returns
    -------
    dict

    """
    area_subset = pn.widgets.Select.from_param(
        self.param.area_subset, name="Subset the data by...", width=225
    )
    area_average_text = pn.widgets.StaticText(
        value="Compute an area average across grid cells within your selected region?",
        name="",
    )
    area_average = pn.widgets.RadioBoxGroup.from_param(
        self.param.area_average, inline=True
    )
    cached_area = pn.widgets.MultiChoice.from_param(
        self.param.cached_area,
        name="Location selection",
        options=list(self.param.cached_area.objects),
        placeholder="Type a location name",
        width=280,
    )
    data_warning = pn.widgets.StaticText.from_param(
        self.param._data_warning, name="", styles={"color": "red"}
    )
    downscaling_method_text = pn.widgets.StaticText(value="", name="Downscaling Method")
    downscaling_method = pn.widgets.RadioBoxGroup.from_param(
        self.param.downscaling_method, inline=False
    )
    projection_info = pn.widgets.StaticText.from_param(
        self.param._projection_info, name=""
    )
    historical_selection_text = pn.widgets.StaticText(
        value="<br>Estimates of recent historical climatic conditions",
        name="Historical Data",
    )
    historical_selection = pn.widgets.CheckBoxGroup.from_param(
        self.param.scenario_historical
    )
    ssp_selection_text = pn.widgets.StaticText(
        value="<br> Shared Socioeconomic Pathways (SSPs) represent different global emissions scenarios",
        name="Future Model Data",
    )
    ssp_selection = pn.widgets.CheckBoxGroup.from_param(self.param.scenario_ssp)
    resolution_text = pn.widgets.StaticText(
        value="",
        name="Model Grid-Spacing",
    )
    resolution = pn.widgets.RadioBoxGroup.from_param(
        self.param.resolution, inline=False
    )
    approach = pn.widgets.RadioBoxGroup.from_param(
        self.param.approach, inline=False, name=""
    )
    approach_text = pn.widgets.StaticText(
        value="",
        name="Approach",
    )
    timescale_text = pn.widgets.StaticText(value="", name="Timescale")
    timescale = pn.widgets.RadioBoxGroup.from_param(
        self.param.timescale, name="", inline=False
    )
    time_slice = pn.widgets.RangeSlider.from_param(
        self.param.time_slice, name="", width=250
    )
    time_slice_text = pn.widgets.StaticText(
        value="How do you want to time-slice the data?", name="Years"
    )
    units_text = pn.widgets.StaticText(name="Variable Units", value="")
    units = pn.widgets.RadioBoxGroup.from_param(self.param.units, inline=False)
    variable = pn.widgets.Select.from_param(self.param.variable, name="", width=225)
    variable_text = pn.widgets.StaticText(name="Variable Type", value="")
    variable_description = pn.widgets.StaticText.from_param(
        self.param.extended_description, name=""
    )
    variable_type = pn.widgets.RadioBoxGroup.from_param(
        self.param.variable_type, inline=True, name=""
    )
    warming_level = pn.widgets.CheckBoxGroup.from_param(
        self.param.warming_level, inline=True, name=""
    )
    warming_level_text = pn.widgets.StaticText(
        value="",
        name="Warming Level (°C)",
    )
    widgets_dict = {
        "area_average": area_average,
        "area_subset": area_subset,
        "cached_area": cached_area,
        "data_warning": data_warning,
        "downscaling_method": downscaling_method,
        "projection_info": projection_info,
        "historical_selection": historical_selection,
        "resolution": resolution,
        "ssp_selection": ssp_selection,
        "approach": approach,
        "timescale": timescale,
        "time_slice": time_slice,
        "units": units,
        "variable": variable,
        "variable_description": variable_description,
        "variable_type": variable_type,
        "warming_level": warming_level,
    }
    text_dict = {
        "area_average_text": area_average_text,
        "downscaling_method_text": downscaling_method_text,
        "historical_selection_text": historical_selection_text,
        "resolution_text": resolution_text,
        "approach_text": approach_text,
        "ssp_selection_text": ssp_selection_text,
        "units_text": units_text,
        "time_slice_text": time_slice_text,
        "timescale_text": timescale_text,
        "variable_text": variable_text,
        "warming_level_text": warming_level_text,
    }

    return widgets_dict | text_dict


def _display_select(self: Select) -> pn.Column:
    """Called by Select at the beginning of the workflow, to capture user
    selections. Displays panel of widgets from which to make selections.
    Modifies ClimateDataSelection, which is used by retrieve() to build an
    appropriate xarray Dataset.

    Returns
    -------
    pn.Column

    """
    # Get formatted panel widgets for each parameter
    widgets = _selections_param_to_panel(self)

    top_level_choices = pn.Column(
        widgets["downscaling_method_text"],
        widgets["downscaling_method"],
        widgets["projection_info"],
    )

    # Choices for variable, unit, timescale, and resolution
    variable_stuff = pn.Row(
        pn.Column(
            widgets["variable_text"],
            widgets["variable_type"],
            widgets["variable"],
            widgets["variable_description"],
            width=300,
        ),
        pn.Column(
            pn.Row(
                pn.Column(widgets["units_text"], widgets["units"], width=100),
                pn.Column(widgets["timescale_text"], widgets["timescale"], width=100),
                pn.Column(widgets["resolution_text"], widgets["resolution"], width=100),
            ),
        ),
    )

    warming_level_approach = pn.Column(
        widgets["warming_level_text"],
        widgets["warming_level"],
    )

    time_approach = pn.Column(
        pn.Row(
            pn.Column(
                widgets["time_slice_text"],
                widgets["time_slice"],
                widgets["historical_selection_text"],
                widgets["historical_selection"],
                widgets["ssp_selection_text"],
                widgets["ssp_selection"],
                width=300,
            ),
            pn.Column(self.scenario_view, width=300),
        ),
    )

    col_1_location = pn.Column(
        self.map_view,
        widgets["area_subset"],
        widgets["cached_area"],
        widgets["area_average_text"],
        widgets["area_average"],
        width=310,
    )

    # Combine panel elements to create the card for the location options
    loc_card = pn.Card(
        col_1_location,
        title="Location Options for the Selected Data",
        collapsible=False,
        width=350,
        styles={
            "header_background": "lightgrey",
            "border-radius": "5px",
            "border": "2px solid black",
            "margin": "10px",
        },
    )

    def approach_options(advanced: bool, approach: str) -> pn.Column:
        """Display only the controls relevant to the selected view and approach."""
        if not advanced:
            return warming_level_approach
        return pn.Column(
            widgets["approach_text"],
            widgets["approach"],
            time_approach if approach == "Time" else warming_level_approach,
        )

    data_card = pn.Card(
        top_level_choices,
        pn.layout.Divider(margin=(-10, 0, 0, 0)),
        variable_stuff,
        pn.layout.Divider(margin=(-10, 0, 0, 0)),
        pn.bind(approach_options, self.param.advanced, self.param.approach),
        widgets["data_warning"],
        title="Data Options in the Cal-Adapt Analytics Engine",
        collapsible=False,
        width=635,
        styles={
            "header_background": "lightgrey",
            "border-radius": "5px",
            "border": "2px solid black",
            "margin": "10px",
        },
    )

    return pn.Column(
        pn.widgets.Checkbox.from_param(self.param.advanced),
        pn.FlexBox(data_card, loc_card, align_items="flex-start"),
    )
