from collections.abc import Mapping
from typing import Any

import holoviews as hv
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import panel as pn
import param
import xarray as xr
from climakitae.core.constants import WARMING_LEVELS
from climakitae.core.paths import (
    HIST_FILE,
    SSP119_FILE,
    SSP126_FILE,
    SSP245_FILE,
    SSP370_FILE,
    SSP585_FILE,
)
from climakitae.explore.threshold_tools import _get_distr_func, _get_fitted_distr
from climakitae.util.colormap import read_ae_colormap
from climakitae.util.utils import area_average, read_csv_file
from holoviews import opts
from scipy.stats import pearson3

from climakitaegui.core.data_interface import (
    ClimateDataSelection,
    _selections_param_to_panel,
)
from climakitaegui.core.data_view import compute_vmin_vmax

hv.extension("bokeh")


_ANOMALY_REFERENCES = {
    "historical (0.8 degC)": 0.8,
    "present day (1.5 deg C)": 1.5,
}


def _normalize_warming_datasets(selection: Any, results: Any) -> dict[str, xr.Dataset]:
    """Validate and name the datasets returned for selected activities."""
    activity_ids = selection.variable_ids_by_activity
    if not activity_ids:
        raise ValueError("Select an available variable before retrieving warming data.")
    # xr.Dataset is also a Mapping (of variables), so test for it first.
    if isinstance(results, Mapping) and not isinstance(results, xr.Dataset):
        datasets = dict(results)
        if set(datasets) != set(activity_ids):
            raise ValueError(
                "Retrieved activities do not match the selected activities: "
                f"expected {sorted(activity_ids)}, got {sorted(datasets)}."
            )
    else:
        if len(activity_ids) != 1:
            raise ValueError(
                "A single dataset was returned for multiple selected activities."
            )
        datasets = {next(iter(activity_ids)): results}
    for activity_id, variable_id in activity_ids.items():
        if variable_id not in datasets[activity_id].data_vars:
            raise KeyError(
                f"Retrieved {activity_id} dataset does not contain "
                f"selected variable {variable_id!r}."
            )
    return datasets


def _warming_level_windows(
    data: xr.DataArray,
    *,
    warming_levels: list[str],
    anomaly: bool,
    reference_level: float,
) -> tuple[xr.DataArray, xr.DataArray]:
    """Return warming-level windows and their time-mean snapshots.

    Anomaly windows subtract the mean of the selected reference-level window
    for each simulation. Missing reference windows remain NaN.
    """
    required_dims = {"warming_level", "sim", "time_delta"}
    if not required_dims.issubset(data.dims):
        missing_dims = sorted(required_dims - set(data.dims))
        raise ValueError(
            "Warming-level data is missing required dimensions: " f"{missing_dims}."
        )
    if data.sizes["warming_level"] == 0:
        raise ValueError("Warming-level data has no warming-level values.")

    available_levels = [float(level) for level in data.warming_level.values]
    template = data.isel(warming_level=0, drop=True)

    def select_window(level: float) -> xr.DataArray:
        matching_level = next(
            (value for value in available_levels if np.isclose(value, level)), None
        )
        if matching_level is None:
            return xr.full_like(template, np.nan, dtype=float)
        return data.sel(warming_level=matching_level, drop=True)

    reference_mean = None
    if anomaly:
        reference_mean = select_window(reference_level).mean("time_delta", skipna=True)

    windows = []
    snapshots = []
    for level in warming_levels:
        window = select_window(float(level))
        if reference_mean is not None:
            window, aligned_reference = xr.align(
                window, reference_mean, join="outer", fill_value=np.nan
            )
            window = window - aligned_reference
        window.attrs = dict(data.attrs)
        if anomaly:
            window.attrs["anomaly_reference_warming_level"] = reference_level
        windows.append(window)
        snapshots.append(window.mean("time_delta", skipna=True))

    levels = [str(float(level)) for level in warming_levels]
    windowed_data = xr.concat(windows, dim=xr.IndexVariable("warming_level", levels))
    snapshot_data = xr.concat(snapshots, dim=xr.IndexVariable("warming_level", levels))
    windowed_data.name = data.name
    snapshot_data.name = data.name
    windowed_data.attrs = dict(windows[0].attrs)
    snapshot_data.attrs = dict(windows[0].attrs)
    return windowed_data, snapshot_data


class WarmingLevels:
    """Retrieve and display ClimateData warming-level results."""

    def __init__(self, wl_params: Any = None) -> None:
        """Create a warming explorer with an optional configured selector."""
        self.wl_params = wl_params if wl_params is not None else WarmingLevelChoose()
        self.warming_levels = self.wl_params.warming_levels
        self.catalog_data = None
        self.sliced_data = None
        self.gwl_snapshots = None
        self.sliced_data_by_activity = {}
        self.gwl_snapshots_by_activity = {}

    def choose_data(self) -> pn.Card:
        """Return the warming-level selection panel."""
        return warming_levels_select(self.wl_params)

    def calculate(self) -> xr.DataArray | dict[str, xr.DataArray]:
        """Retrieve data and calculate per-activity warming-level snapshots."""
        if (
            "LOCA2" in self.wl_params.variable_ids_by_activity
            and not self.wl_params.loca2_runtime_acknowledged
        ):
            raise ValueError(
                "LOCA2 warming calculations can take a long time. "
                "Confirm the runtime warning in choose_data(), or set "
                "wl_params.loca2_runtime_acknowledged = True, before calculate()."
            )
        results = self.wl_params.retrieve()
        datasets = _normalize_warming_datasets(self.wl_params, results)
        self.catalog_data = (
            datasets if len(datasets) > 1 else next(iter(datasets.values()))
        )
        self.warming_levels = self.wl_params.warming_levels
        self.sliced_data_by_activity = {}
        self.gwl_snapshots_by_activity = {}
        for activity_id, variable_id in self.wl_params.variable_ids_by_activity.items():
            variable = datasets[activity_id][variable_id]
            windows, snapshots = _warming_level_windows(
                variable,
                warming_levels=self.warming_levels,
                anomaly=self.wl_params.anom == "Yes",
                reference_level=self.wl_params.anomaly_reference_level,
            )
            windows = windows.rename({"sim": "all_sims"})
            self.sliced_data_by_activity[activity_id] = {
                level: windows.sel(warming_level=[level])
                for level in self.warming_levels
            }
            self.gwl_snapshots_by_activity[activity_id] = snapshots.rename(
                {"sim": "all_sims"}
            )
        if len(self.gwl_snapshots_by_activity) == 1:
            activity_id = next(iter(self.gwl_snapshots_by_activity))
            self.sliced_data = self.sliced_data_by_activity[activity_id]
            self.gwl_snapshots = self.gwl_snapshots_by_activity[activity_id]
        else:
            self.sliced_data = self.sliced_data_by_activity
            self.gwl_snapshots = self.gwl_snapshots_by_activity
        return self.gwl_snapshots

    def visualize(self) -> pn.viewable.Viewable:
        """Build the IPCC context plot and warming-level maps."""
        if self.gwl_snapshots is None:
            raise RuntimeError("Run calculate() before visualize().")
        self.wl_viz_by_activity = {
            activity_id: WarmingLevelVisualize(
                gwl_snapshots=snapshots,
                wl_params=self.wl_params,
                warming_levels=self.wl_params.warming_levels,
            )
            for activity_id, snapshots in self.gwl_snapshots_by_activity.items()
        }
        views = []
        for activity_id, visualizer in self.wl_viz_by_activity.items():
            visualizer.compute_stamps()
            views.append((activity_id, warming_levels_visualize(visualizer)))
        return views[0][1] if len(views) == 1 else pn.Tabs(*views)


def _get_cmap(variable: str, variable_descriptions: pd.DataFrame, vmin: float) -> list:
    """Set colormap depending on variable and minimum value in data
    See read_ae_colormap function for more info on function output

    Parameters
    ----------
    variable : str
        Display name of variable
    variable_descriptions : pd.DataFrame
        climakitae package data with variable descriptions and corresponding colormaps
    vmin : float
        minimum value of data

    Returns
    -------
    cmap : list
        Colormap

    """

    # Moisture/precip-related variables
    moisture_variables = [
        "Precipitation (total)",
        "Water Vapor Mixing Ratio at 2m",
        "Snowfall (snow and ice)",
        "Precipitation (cumulus portion only)",
        "Precipitation (grid-scale portion only)",
        "Subsurface runoff",
        "Surface runoff",
        "Snow water equivalent",
        "Snowfall",
        "Precipitation (convective only)",
    ]

    # Get colormap based on variable
    cmap_name = variable_descriptions[
        variable_descriptions["display_name"] == variable
    ]["colormap"].values[0]

    # Force reset to diverging if data is diverging but default variable colormap is not
    if (vmin < 0) and ("ae_diverging" not in cmap_name):
        if variable in moisture_variables:
            cmap_name = "ae_diverging_r"  # Reverse diverging colormap
        else:
            cmap_name = "ae_diverging"

    # Force reset diverging cmap to ae_orange or ae_blue if minimum value is greater than 0
    if (cmap_name == "ae_diverging") and (vmin >= 0):
        # Set to reverse diverging for moisture related variables
        if variable in moisture_variables:
            cmap_name = "ae_blue"
        else:
            cmap_name = "ae_orange"

    # Read colormap hex
    cmap = read_ae_colormap(cmap=cmap_name, cmap_hex=True)
    return cmap


def _select_one_gwl(one_gwl, snapshots):
    """This needs to happen in two places. You have to drop the sims
    which are nan because they don't reach that warming level, else the
    plotting functions and cross-sim statistics will get confused.
    But it's important that you drop it from a copy, or it may modify the
    original data.

    """
    all_plot_data = snapshots.sel(warming_level=one_gwl).copy()
    all_plot_data = all_plot_data.dropna("all_sims", how="all")
    return all_plot_data


def _check_single_spatial_dims(da: xr.DataArray):
    """This checks needs to happen to determine whether or not the plots in postage stamps should be image plots or bar plots, depending on whether or not one of the spatial dimensions is <= a length of 1.

    Parameters
    ----------
    da : xr.DataArray
        Input data

    Returns
    -------
    bool

    """
    if set(["lat", "lon"]).issubset(set(da.dims)):
        if len(da.lat) <= 1 or len(da.lon) <= 1:
            return True
    elif set(["x", "y"]).issubset(set(da.dims)):
        if len(da.x) <= 1 or len(da.y) <= 1:
            return True
    return False


class WarmingLevelChoose(ClimateDataSelection):
    """Configure ClimateData retrieval for the warming-level explorer."""

    anom = param.Selector(
        default="Yes",
        objects=["Yes", "No"],
        doc="Return anomalies from a selected warming-level reference?",
    )
    anom_reference = param.Selector(
        default="historical (0.8 degC)",
        objects=list(_ANOMALY_REFERENCES),
        label="Anomaly reference",
    )
    warming_level = param.ListSelector(
        default=list(WARMING_LEVELS), objects=list(WARMING_LEVELS)
    )
    loca2_runtime_acknowledged = param.Boolean(
        default=False,
        label="I understand that LOCA2 warming calculations can take a long time.",
    )

    def __init__(self, **params):
        """Create a warming selection with legacy-equivalent defaults."""
        defaults = {
            "approach": "Warming Level",
            "downscaling_method": "Dynamical",
            "scenario_historical": ["Historical Climate"],
            "scenario_ssp": ["SSP 2-4.5", "SSP 3-7.0", "SSP 5-8.5"],
            "area_average": "No",
            "resolution": "45 km",
            "time_slice": (1980, 2100),
            "timescale": "monthly",
            "area_subset": "states",
            "cached_area": ["California"],
            "variable": "Air Temperature at 2m",
            "warming_level": list(WARMING_LEVELS),
        }
        defaults.update(params)
        super().__init__(**defaults)

    @property
    def warming_levels(self) -> list[str]:
        """Return target levels, excluding only the selected reference level."""
        reference = self.anomaly_reference_level
        return [
            str(float(level))
            for level in WARMING_LEVELS
            if self.anom != "Yes" or not np.isclose(level, reference)
        ]

    @property
    def anomaly_reference_level(self) -> float:
        """Return the numeric value for the selected anomaly reference."""
        return _ANOMALY_REFERENCES[self.anom_reference]

    def _selection_dict(self) -> dict:
        """Include all requested target and reference levels in the query."""
        selection = super()._selection_dict()
        query_levels = [float(level) for level in self.warming_levels]
        if self.anom == "Yes":
            query_levels.append(self.anomaly_reference_level)
        selection["warming_level"] = sorted(set(query_levels))
        return selection


def _select_one_gwl(one_gwl, snapshots):
    """This needs to happen in two places. You have to drop the sims
    which are nan because they don't reach that warming level, else the
    plotting functions and cross-sim statistics will get confused.
    But it's important that you drop it from a copy, or it may modify the
    original data.

    """
    all_plot_data = snapshots.sel(warming_level=one_gwl).copy()
    all_plot_data = all_plot_data.dropna("all_sims", how="all")
    return all_plot_data


def _check_single_spatial_dims(da: xr.DataArray) -> bool:
    """This checks needs to happen to determine whether or not the plots in postage stamps should be image plots
    or bar plots, depending on whether or not one of the spatial dimensions is <= a length of 1.

    Parameters
    ----------
    da : xr.DataArray

    Returns
    -------
    bool

    """
    if set(["lat", "lon"]).issubset(set(da.dims)):
        if len(da.lat) <= 1 or len(da.lon) <= 1:
            return True
    elif set(["x", "y"]).issubset(set(da.dims)):
        if len(da.x) <= 1 or len(da.y) <= 1:
            return True
    return False


def _unavailable_simulations(data: xr.DataArray) -> list[str]:
    """Return simulations with no valid values in a warming-level snapshot."""
    return [
        str(simulation)
        for simulation in data.simulation.values
        if data.sel(simulation=simulation).isnull().all().item()
    ]


def warming_levels_select(self) -> pn.Card:
    """An initial pared-down version of the Select panel, with fewer options exposed,
    to help the user select a variable and location for further warming level steps.

    """
    widgets = _selections_param_to_panel(self)

    data_choices = pn.Column(
        widgets["variable_text"],
        widgets["variable"],
        widgets["variable_description"],
        widgets["units_text"],
        widgets["units"],
        widgets["timescale_text"],
        widgets["timescale"],
        widgets["resolution_text"],
        widgets["resolution"],
        width=250,
    )

    col_1_location = pn.Column(
        self.map_view,
        widgets["area_subset"],
        widgets["cached_area"],
        widgets["latitude"],
        widgets["longitude"],
        width=220,
    )

    gwl_specific = pn.Row(
        pn.Column(
            pn.widgets.StaticText(
                value=self.param.warming_level_window.doc,
                name="",
            ),
            pn.widgets.IntSlider.from_param(self.param.warming_level_window, name=""),
            width=250,
        ),
        pn.Column(
            pn.widgets.StaticText(value=self.param.anom.doc, name=""),
            pn.widgets.RadioBoxGroup.from_param(self.param.anom, name="", inline=True),
            pn.widgets.Select.from_param(
                self.param.anom_reference, name="Anomaly reference", width=220
            ),
            width=220,
        ),
    )

    most_things = pn.Row(data_choices, col_1_location)

    # Panel overall structure:
    all_things = pn.Column(
        pn.Row(
            pn.Column(
                widgets["downscaling_method_text"],
                widgets["downscaling_method"],
                width=270,
            ),
            pn.Column(
                widgets["data_warning"],
                width=120,
            ),
        ),
        most_things,
        gwl_specific,
        pn.pane.Alert(
            "LOCA2 (Statistical) warming calculations can take much longer than "
            "three minutes. Larger areas and more simulations increase the runtime. "
            "Confirm below before calculating LOCA2 results.",
            alert_type="warning",
            width=570,
        ),
        pn.widgets.Checkbox.from_param(self.param.loca2_runtime_acknowledged),
        pn.pane.Markdown(
            "All warming levels are relative to 1850–1900. Anomalies compare the "
            "target window with the selected reference level. This replaces the "
            "legacy 1981–2010 anomaly baseline.",
            width=570,
        ),
    )

    return pn.Card(
        all_things,
        title="Choose Data to Explore at Global Warming Levels",
        collapsible=False,
        width=600,
        styles={
            "header_background": "lightgrey",
            "border-radius": "5px",
            "border": "2px solid black",
            "margin": "10px",
        },
    )


class WarmingLevelVisualize(param.Parameterized):
    """Create Warming Levels panel GUI

    Attributes
    ----------
    warmlevel : float
    ssp : str

    """

    ## Intended to be accessed through WarmingLevels class.
    ## Allows the user to toggle between several data options.
    ## Produces dynamically updating gwl snapshot maps.

    # Read in GMT context plot data
    ssp119_data = read_csv_file(SSP119_FILE, index_col="Year")
    ssp126_data = read_csv_file(SSP126_FILE, index_col="Year")
    ssp245_data = read_csv_file(SSP245_FILE, index_col="Year")
    ssp370_data = read_csv_file(SSP370_FILE, index_col="Year")
    ssp585_data = read_csv_file(SSP585_FILE, index_col="Year")
    hist_data = read_csv_file(HIST_FILE, index_col="Year")

    warmlevel = param.Selector(
        default=1.5, objects=[1.5, 2, 3, 4], doc="Warming level in degrees Celcius."
    )
    ssp = param.Selector(
        default="All",
        objects=[
            "All",
            "SSP 1-1.9",
            "SSP 1-2.6",
            "SSP 2-4.5",
            "SSP 3-7.0",
            "SSP 5-8.5",
        ],
        doc="Shared Socioeconomic Pathway.",
    )

    def __init__(self, gwl_snapshots, wl_params, warming_levels):
        """Two things are passed in where this is initialized, and come in through
        *args, and **params

        Parameters
        ----------
        wl_params : WarmingLevelParameters
        gwl_snapshots : xr.DataArray
            anomalies at each warming level

        """
        # super().__init__(*args, **params)
        super().__init__()
        self.gwl_snapshots = gwl_snapshots
        self.wl_params = wl_params
        self.warming_levels = warming_levels
        levels = [float(level) for level in warming_levels]
        self.param.warmlevel.objects = levels
        self.warmlevel = 1.5 if 1.5 in levels else levels[0]
        self.variable_descriptions = pd.DataFrame(wl_params._variable_descriptions)

    def compute_stamps(self):
        """Load the time-mean snapshots once, then build all postage stamps."""
        self.gwl_snapshots = self.gwl_snapshots.compute()
        self.main_stamps = GCM_PostageStamps_MAIN_compute(self)
        self.stats_stamps = GCM_PostageStamps_STATS_compute(self)

    @param.depends("warmlevel", watch=True)
    def GCM_PostageStamps_MAIN(self):
        return self.main_stamps[str(float(self.warmlevel))]

    @param.depends("warmlevel", watch=True)
    def GCM_PostageStamps_STATS(self):
        return self.stats_stamps[str(float(self.warmlevel))]

    @param.depends("warmlevel", "ssp", watch=True)
    def GMT_context_plot(self):
        """Display GMT plot using package data that updates whenever the warming level or SSP is changed by the user."""
        ## Plot dimensions
        width = 575
        height = 300

        ## Plot figure
        hist_t = np.arange(1950, 2015, 1)
        cmip_t = np.arange(2015, 2100, 1)

        ## https://pyam-iamc.readthedocs.io/en/stable/tutorials/ipcc_colors.html
        c119 = "#00a9cf"
        c126 = "#003466"
        c245 = "#f69320"
        c370 = "#df0000"
        c585 = "#980002"

        ipcc_data = self.hist_data.hvplot(
            y="Mean", color="k", label="Historical", width=width, height=height
        ) * self.hist_data.hvplot.area(
            x="Year",
            y="5%",
            y2="95%",
            alpha=0.1,
            color="k",
            ylabel="°C",
            xlabel="",
            ylim=[-1, 5],
            xlim=[1950, 2100],
        )
        match self.ssp:
            case "All":
                ipcc_data = (
                    ipcc_data
                    * self.ssp119_data.hvplot(y="Mean", color=c119, label="SSP1-1.9")
                    * self.ssp126_data.hvplot(y="Mean", color=c126, label="SSP1-2.6")
                    * self.ssp245_data.hvplot(y="Mean", color=c245, label="SSP2-4.5")
                    * self.ssp370_data.hvplot(y="Mean", color=c370, label="SSP3-7.0")
                    * self.ssp585_data.hvplot(y="Mean", color=c585, label="SSP5-8.5")
                )
            case "SSP 1-1.9":
                ipcc_data = ipcc_data * self.ssp119_data.hvplot(
                    y="Mean", color=c119, label="SSP1-1.9"
                )
            case "SSP 1-2.6":
                ipcc_data = ipcc_data * self.ssp126_data.hvplot(
                    y="Mean", color=c126, label="SSP1-2.6"
                )
            case "SSP 2-4.5":
                ipcc_data = ipcc_data * self.ssp245_data.hvplot(
                    y="Mean", color=c245, label="SSP2-4.5"
                )
            case "SSP 3-7.0":
                ipcc_data = ipcc_data * self.ssp370_data.hvplot(
                    y="Mean", color=c370, label="SSP3-7.0"
                )
            case "SSP 5-8.5":
                ipcc_data = ipcc_data * self.ssp585_data.hvplot(
                    y="Mean", color=c585, label="SSP5-8.5"
                )
            case _:
                raise ValueError(
                    'ssp needs to be one of "All", "SSP 1-1.9", "SSP 1-2.6", "SSP 2-4.5", "SSP 3-7.0", "SSP 5-8.5"'
                )

        # SSP intersection lines
        cmip_t = np.arange(2015, 2101, 1)

        # Warming level connection lines & additional labeling
        warmlevel_line = hv.HLine(self.warmlevel).options(
            color="black", line_width=1.0
        ) * hv.Text(
            x=1964,
            y=self.warmlevel + 0.25,
            fontsize=8,
            text=".    " + str(self.warmlevel) + "°C warming level",
        )

        # Create plot
        to_plot = ipcc_data * warmlevel_line

        if self.ssp != "All":
            # Label to give addional plot info
            info_label = "Intersection information"

            # Add interval line and shading around selected SSP
            ssp_dict = {
                "SSP 1-1.9": (self.ssp119_data, c119),
                "SSP 1-2.6": (self.ssp126_data, c126),
                "SSP 2-4.5": (self.ssp245_data, c245),
                "SSP 3-7.0": (self.ssp370_data, c370),
                "SSP 5-8.5": (self.ssp585_data, c585),
            }

            ssp_selected = ssp_dict[self.ssp][0]  # data selected
            ssp_color = ssp_dict[self.ssp][1]  # color corresponding to ssp selected

            # Shading around selected SSP
            ci_label = "90% interval"
            ssp_shading = ssp_selected.hvplot.area(
                x="Year", y="5%", y2="95%", alpha=0.28, color=ssp_color, label=ci_label
            )
            to_plot = to_plot * ssp_shading

            # If the mean/upperbound/lowerbound does not cross threshold,
            # set to 2100 (not visible)
            if (np.argmax(ssp_selected["Mean"] > self.warmlevel)) > 0:
                # Add dashed line
                label1 = "Warming level reached"
                year_warmlevel_reached = (
                    ssp_selected.where(ssp_selected["Mean"] > self.warmlevel)
                    .dropna()
                    .index[0]
                )

                ssp_int = hv.Curve(
                    [[year_warmlevel_reached, -2], [year_warmlevel_reached, 10]],
                    label=label1,
                ).opts(opts.Curve(color=ssp_color, line_dash="dashed", line_width=1))
                ssp_int = ssp_int * hv.Text(
                    x=year_warmlevel_reached - 2,
                    y=4.5,
                    text=str(int(year_warmlevel_reached)),
                    rotation=90,
                    label=label1,
                ).opts(opts.Text(fontsize=8, color=ssp_color))
                to_plot *= ssp_int  # Add to plot

            if (np.argmax(ssp_selected["95%"] > self.warmlevel)) > 0 and (
                np.argmax(ssp_selected["5%"] > self.warmlevel)
            ) > 0:
                # Make 95% CI line
                x_95 = cmip_t[0] + np.argmax(ssp_selected["95%"] > self.warmlevel)
                ssp_firstdate = hv.Curve([[x_95, -2], [x_95, 10]], label=ci_label).opts(
                    opts.Curve(color=ssp_color, line_width=1)
                )
                to_plot *= ssp_firstdate

                # Make 5% CI line
                x_5 = cmip_t[0] + np.argmax(ssp_selected["5%"] > self.warmlevel)
                ssp_lastdate = hv.Curve([[x_5, -2], [x_5, 10]], label=ci_label).opts(
                    opts.Curve(color=ssp_color, line_width=1)
                )
                to_plot *= ssp_lastdate

                ## Bar to connect firstdate and lastdate of threshold cross
                bar_y = -0.5
                yr_len = [(x_95, bar_y), (x_5, bar_y)]
                yr_rng = np.argmax(ssp_selected["5%"] > self.warmlevel) - np.argmax(
                    ssp_selected["95%"] > self.warmlevel
                )
                if yr_rng > 0:
                    interval = hv.Curve(
                        [[x_95, bar_y], [x_5, bar_y]], label=ci_label
                    ).opts(opts.Curve(color=ssp_color, line_width=1)) * hv.Text(
                        x=x_95 + 5,
                        y=bar_y + 0.25,
                        text=str(yr_rng) + "yrs",
                        label=ci_label,
                    ).opts(
                        opts.Text(fontsize=8, color=ssp_color)
                    )

                    to_plot *= interval

        to_plot.opts(
            opts.Overlay(
                title="Global mean surface temperature change relative to 1850-1900",
                fontsize=12,
            )
        )
        to_plot.opts(legend_position="bottom", fontsize=10)
        return to_plot


def GCM_PostageStamps_MAIN_compute(wl_viz: WarmingLevelVisualize) -> dict:
    """Make plots by warming level. Add to dictionary

    Parameters
    ----------
    wl_viz : WarmingLevelVisualize

    Returns
    -------
    dict

    """
    warm_level_dict = {}
    for warmlevel in wl_viz.warming_levels:

        # Get data for just that warming level
        # Rename simulation dimension to make the plot titles more intuitive
        data_to_plot = wl_viz.gwl_snapshots.sel(warming_level=warmlevel).rename(
            {"all_sims": "simulation"}
        )
        unavailable = _unavailable_simulations(data_to_plot)

        if not data_to_plot.sizes["simulation"] or len(unavailable) == len(
            data_to_plot.simulation
        ):
            window_description = (
                "target or reference window"
                if wl_viz.wl_params.anom == "Yes"
                else "target window"
            )
            warm_level_dict[warmlevel] = pn.widgets.StaticText(
                value=(
                    f"<b>No simulations have a valid {window_description}.</b>"
                    "<br>Unavailable: " + ", ".join(unavailable)
                ),
                width=300,
                style={
                    "border": "1.2px red solid",
                    "padding": "5px",
                    "border-radius": "4px",
                    "font-size": "13px",
                },
            )
            continue

        data_to_plot = data_to_plot.dropna("simulation", how="all")

        # Get min and max to use for colorbar
        vmin, vmax, sopt = compute_vmin_vmax(data_to_plot.min(), data_to_plot.max())

        # Get cmap
        cmap = _get_cmap(wl_viz.wl_params.variable, wl_viz.variable_descriptions, vmin)

        # If there are less than or equal to four simulations, make postage stamps
        if len(data_to_plot.simulation.values) <= 4:

            # if there's only one data point, make a scatter plot
            if _check_single_spatial_dims(data_to_plot):
                wl_plots = (
                    data_to_plot.hvplot.scatter(
                        x="lon",
                        y="lat",
                        marker="s",
                        s=150,
                        frame_width=220,
                        hover_cols=data_to_plot.name,
                    )
                    .layout()
                    .cols(2)
                )
                wl_plots.opts(toolbar="right")  # Set toolbar location
                wl_plots.opts(
                    title=data_to_plot.name
                    + " for "
                    + str(warmlevel)
                    + "°C Warming by Simulation"
                )  # Add suptitle

                # Add titles to each subplot
                # this removes the default "simulation:" at the beginning
                for pl, sim_name in zip(wl_plots, data_to_plot.simulation.values):
                    pl.opts(title=sim_name)

            # Otherwise, create postage stamp plots
            else:
                wl_plots = (
                    data_to_plot.hvplot.quadmesh(
                        x="lon",
                        y="lat",
                        col_wrap="simulation",
                        clim=(vmin, vmax),
                        cmap=cmap,
                        symmetric=sopt,
                        colorbar=False,
                        shared_axis=True,
                        rasterize=True,  # set to True, otherwise hvplot has a bug where hovertool leaves a question mark
                        frame_width=220,
                    )
                    .layout()
                    .cols(2)
                )

                wl_plots.opts(toolbar="right")  # Set toolbar location
                wl_plots.opts(
                    title=data_to_plot.name
                    + " for "
                    + str(warmlevel)
                    + "°C Warming by Simulation"
                )  # Add suptitle

                # Add titles to each subplot
                # this removes the default "simulation:" at the beginning
                for pl, sim_name in zip(wl_plots, data_to_plot.simulation.values):
                    pl.opts(title=sim_name)

                # Add a shared colorbar to the right of the plots
                shared_colorbar = (
                    wl_plots.values()[0]
                    .clone()
                    .opts(
                        colorbar=True,
                        frame_width=0,
                        frame_height=500,
                        show_frame=False,
                        shared_axes=False,
                        xaxis=None,
                        yaxis=None,
                        toolbar=None,
                        title="",
                        colorbar_opts={
                            "width": 20,
                            "height": 400,
                            "title": data_to_plot.name
                            + " ("
                            + data_to_plot.attrs["units"]
                            + ")",
                        },
                    )
                )

                # Create panel object: combine plot with shared colorbar
                wl_plots = pn.Row(wl_plots + shared_colorbar)

            # Add to dictionary
            plot = wl_plots

        # If there are more than 4 simulations, make a dropdown
        else:

            # if there's only one data point, make a scatter plot
            if _check_single_spatial_dims(data_to_plot):
                wl_plot = data_to_plot.hvplot.scatter(
                    x="lon",
                    y="lat",
                    hover_cols=data_to_plot.name,
                    col_wrap="simulation",
                    clabel=data_to_plot.name + " (" + data_to_plot.attrs["units"] + ")",
                    marker="s",
                    s=150,
                    frame_width=450,
                    widget_location="bottom",
                )

            else:
                wl_plot = data_to_plot.hvplot.quadmesh(
                    x="lon",
                    y="lat",
                    col_wrap="simulation",
                    clim=(vmin, vmax),
                    cmap=cmap,
                    clabel=data_to_plot.name + " (" + data_to_plot.attrs["units"] + ")",
                    rasterize=True,
                    frame_width=450,
                    widget_location="bottom",
                )

            # Add to dictionary
            plot = pn.Row(wl_plot)

        if unavailable:
            plot = pn.Column(
                pn.pane.Markdown(
                    "**Unavailable simulations:** " + ", ".join(unavailable)
                ),
                plot,
            )
        warm_level_dict[warmlevel] = plot

    return warm_level_dict


def GCM_PostageStamps_STATS_compute(wl_viz: WarmingLevelVisualize) -> dict:
    """Compute helper for stats postage stamps.
    Returns dictionary of warming levels to stats visuals.

    Parameters
    ----------
    wl_viz : WarmingLevelVisualize

    Returns
    -------
    dict

    """
    # Get data to plot
    warm_level_dict = {}
    for warmlevel in wl_viz.warming_levels:
        all_plot_data = _select_one_gwl(warmlevel, wl_viz.gwl_snapshots)
        if all_plot_data.all_sims.size != 0:

            # compute stats
            def get_name(simulation, my_func_name):
                return f"{my_func_name}: {simulation}"

            def arg_median(data):
                """
                Returns the simulation closest to the median.
                """
                return str(
                    data.loc[
                        data == data.quantile(0.5, "all_sims", method="nearest")
                    ].all_sims.values[0]
                )

            def find_sim(all_plot_data, area_avgs, stat_funcs, my_func):
                if my_func == "Median":
                    one_sim = all_plot_data.sel(all_sims=stat_funcs[my_func](area_avgs))
                else:
                    which_sim = area_avgs.reduce(stat_funcs[my_func], dim="all_sims")
                    one_sim = all_plot_data.isel(all_sims=which_sim.values)
                one_sim.all_sims.values = get_name(
                    one_sim.all_sims.values.item(),
                    my_func,
                )
                return one_sim

            area_avgs = area_average(all_plot_data)
            stat_funcs = {
                "Minimum": np.argmin,
                "Maximum": np.argmax,
                "Median": arg_median,
            }
            stats = xr.concat(
                [
                    find_sim(all_plot_data, area_avgs, stat_funcs, one_func)
                    for one_func in stat_funcs
                ],
                dim="all_sims",
            ).rename({"all_sims": "simulation"})

            # Get min and max to use for colorbar
            vmin, vmax, sopt = compute_vmin_vmax(
                all_plot_data.min(), all_plot_data.max()
            )

            # Get cmap
            cmap = _get_cmap(
                wl_viz.wl_params.variable, wl_viz.variable_descriptions, vmin
            )

            # Colorbar label and plot suptitle
            clabel = all_plot_data.name + " (" + all_plot_data.attrs["units"] + ")"
            title = "Cross-Simulation Statistics for " + str(warmlevel) + "°C Warming"

            if _check_single_spatial_dims(all_plot_data):
                only_sims = area_average(stats)
                wl_plots = only_sims.hvplot.bar(
                    x="simulation", xlabel="Simulation", ylabel=clabel, title=title
                ).opts(multi_level=False, show_legend=False)

            else:
                wl_plots = (
                    stats.hvplot.quadmesh(
                        x="lon",
                        y="lat",
                        col_wrap="simulation",
                        clim=(vmin, vmax),
                        cmap=cmap,
                        symmetric=sopt,
                        colorbar=False,
                        shared_axis=True,
                        rasterize=True,  # set to True, otherwise hvplot has a bug where hovertool leaves a question mark
                        frame_width=260,
                    )
                    .layout()
                    .cols(2)
                )

                wl_plots.opts(toolbar="right")  # Set toolbar location
                wl_plots.opts(title=title)  # Add suptitle

                # Add titles to each subplot
                # this removes the default "simulation:" at the beginning
                for pl, sim_name in zip(wl_plots, stats.simulation.values):
                    pl.opts(title=sim_name)

                # Add a shared colorbar to the right of the plots
                shared_colorbar = (
                    wl_plots.values()[0]
                    .clone()
                    .opts(
                        colorbar=True,
                        frame_width=0,
                        frame_height=500,
                        show_frame=False,
                        shared_axes=False,
                        xaxis=None,
                        yaxis=None,
                        toolbar=None,
                        title="",
                        colorbar_opts={
                            "width": 20,
                            "height": 300,
                            "title": clabel,
                        },
                    )
                )

                # Create panel object: combine plot with shared colorbar
                wl_plots = pn.Row(wl_plots + shared_colorbar)

            warm_level_dict[warmlevel] = wl_plots

        # This means that there does not exist any simulations that reach this degree of warming (WRF models).
        else:
            # Pass in a dummy visualization for now to stay consistent with viz data structures
            warm_level_dict[warmlevel] = pn.widgets.StaticText(
                value=("<b>No simulations have valid data for this warming level.</b>"),
                width=300,
                style={
                    "border": "1.2px red solid",
                    "padding": "5px",
                    "border-radius": "4px",
                    "font-size": "13px",
                },
            )

    return warm_level_dict


def warming_levels_visualize(wl_viz: WarmingLevelVisualize) -> pn.Column:
    """Create panel doodad!

    Parameters
    ----------
    wl_viz : WarmingLevelVisualize

    Returns
    -------
    pn.Column

    """
    GMT_plot = pn.Card(
        pn.Column(
            (
                "Shading around selected global emissions scenario shows the 90% interval"
                " across different simulations. Dotted line indicates when the multi-model"
                " ensemble reaches the selected warming level, while solid vertical lines"
                " indicate when the earliest and latest simulations of that scenario reach"
                " the warming level. Figure and data are reproduced from the"
                " [IPCC AR6 Summary for Policymakers Fig 8]"
                "(https://www.ipcc.ch/report/ar6/wg1/figures/summary-for-policymakers/figure-spm-8/)."
            ),
            pn.widgets.Select.from_param(wl_viz.param.ssp, name="Scenario", width=250),
            wl_viz.GMT_context_plot,
        ),
        title="When do different scenarios reach the warming level?",
        collapsible=False,
        width=850,
        height=600,
        styles={
            "header_background": "lightgrey",
            "border-radius": "5px",
            "border": "2px solid black",
            "margin": "10px",
        },
    )

    postage_stamps_MAIN = pn.Column(
        pn.widgets.StaticText(
            value=(
                f"Panels show the {2 * wl_viz.wl_params.warming_level_window}-year "
                "average centered on the year that each "
                "GCM run (each panel) reaches the specified warming level. "
                "If you selected 'Yes' for anomalies, maps show the target-window mean "
                "minus the selected reference-window mean. "
                "An empty plot indicates the warming level was never reached for that simulation."
            ),
            width=800,
        ),
        wl_viz.GCM_PostageStamps_MAIN,
    )

    postage_stamps_STATS = pn.Column(
        pn.widgets.StaticText(
            value=(
                "Panels show the median, minimum, or maximum conditions"
                " across all models. These statistics are computed from the data"
                " in the first panel."
            ),
            width=800,
        ),
        wl_viz.GCM_PostageStamps_STATS,
    )

    map_tabs = pn.Card(
        pn.Row(
            pn.widgets.StaticText(name="", value="Warming level (°C)"),
            pn.widgets.RadioButtonGroup.from_param(wl_viz.param.warmlevel, name=""),
            width=230,
        ),
        pn.Tabs(
            ("Maps of individual simulations", postage_stamps_MAIN),
            (
                "Maps of cross-model statistics: median/max/min",
                postage_stamps_STATS,
            ),
            dynamic=True,
        ),
        title="Regional response at selected warming level",
        width=850,
        height=800,
        collapsible=False,
        styles={
            "header_background": "lightgrey",
            "border-radius": "5px",
            "border": "2px solid black",
            "margin": "10px",
        },
    )

    warming_panel = pn.Column(GMT_plot, map_tabs)
    return warming_panel


def _make_hvplot(
    data: xr.DataArray,
    clabel: str,
    clim: tuple[int, int],
    cmap: str,
    sopt: bool,
    title: str,
    width: int = 225,
    height: int = 210,
) -> hv.element.Image | hv.element.Scatter:
    """Make single map

    Parameters
    ----------
    data : xr.DataArray
    clabel : str
    clim : tuple[int, int]
    cmap : str
    sopt : bool
    title : str
    width : int
    height : int

    Returns
    -------
    holoviews.element.Image | holoviews.element.Scatter

    """
    if len(data.x) > 1 and len(data.y) > 1:
        # If data has more than one grid cell, make a pretty map
        _plot = data.hvplot.image(
            x="x",
            y="y",
            grid=True,
            width=width,
            height=height,
            xaxis=None,
            yaxis=None,
            clabel=clabel,
            clim=clim,
            cmap=cmap,
            symmetric=sopt,
            title=title,
        )
    else:
        # Make a scatter plot if it's just one grid cell
        _plot = data.hvplot.scatter(
            x="x",
            y="y",
            hover_cols=data.name,
            grid=True,
            width=width,
            height=height,
            xaxis=None,
            yaxis=None,
            clabel=clabel,
            clim=clim,
            cmap=cmap,
            symmetric=sopt,
            title=title,
            s=150,  # Size of marker
        )
    return _plot


def fit_models_and_plots(
    new_data: xr.DataArray, trad_data: xr.DataArray, dist_name: str
):
    """Given a xr.DataArray and a distribution name, fit the distribution to the data, and generate
    a plot denoting a histogram of the data and the fitted distribution to the data.

    Parameters
    ----------
    new_data : xr.DataArray
    trad_data : xr.DataArray
    dist_name : str

    """
    plt.figure(figsize=(10, 5))

    # Get and fit distribution for new method data and traditional method data
    func = _get_distr_func(dist_name)
    new_fitted_dist = _get_fitted_distr(new_data, dist_name, func)
    trad_fitted_dist = _get_fitted_distr(trad_data, dist_name, func)

    # Get params from distribution
    new_params = new_fitted_dist[0].values()
    trad_params = trad_fitted_dist[0].values()

    # Create histogram for new method data and traditional method data
    counts, bins = np.histogram(new_data)
    plt.hist(
        bins[:-1],
        5,
        weights=counts / sum(counts),
        label="New GWL counts",
        lw=3,
        fc=(1, 0, 0, 0.5),
    )

    counts, bins = np.histogram(trad_data)
    plt.hist(
        bins[:-1],
        5,
        weights=counts / sum(counts),
        label="Traditional counts",
        lw=3,
        fc=(0, 0, 1, 0.5),
    )

    # Plotting pearson3 PDFs
    skew, loc, scale = new_params
    x = np.linspace(func.ppf(0.01, skew), func.ppf(0.99, skew), 5000)
    plt.plot(x, func.pdf(x, skew), "r-", lw=2, alpha=0.6, label="pearson3 curve new")
    new_left, new_right = pearson3.interval(0.95, skew, loc, scale)

    skew, loc, scale = trad_params
    x = np.linspace(func.ppf(0.01, skew), func.ppf(0.99, skew), 5000)
    plt.plot(x, func.pdf(x, skew), "b-", lw=2, alpha=0.6, label="pearson3 curve trad.")
    trad_left, trad_right = pearson3.interval(0.95, skew, loc, scale)

    # Plotting confidence intervals
    plt.axvline(new_left, color="r", linestyle="dashed", label="95% CI new")
    plt.axvline(new_right, color="r", linestyle="dashed")
    plt.axvline(trad_left, color="b", linestyle="dashed", label="95% CI trad.")
    plt.axvline(trad_right, color="b", linestyle="dashed")

    # Plotting rest of chart attributes
    plt.xlabel("Log of Extreme Heat Days Count")
    plt.ylabel("Probability Density")
    plt.legend()
    plt.title("Fitting Pearson3 Distributions to Log-Scaled Extreme Heat Days Counts")
    plt.xlim(left=0.5, right=max(max(new_data), max(trad_data)))
    plt.ylim(top=1)
    plt.show()

    return new_params, trad_params


class IPCCVisualize:
    """Class for standalone visualization of IPCC warming trajectories.

    This class provides functionality to create interactive visualizations of global
    mean surface temperature changes under different Shared Socioeconomic Pathways (SSPs)
    from IPCC AR6, including historical data and projections through 2100.

    Attributes
    ----------
    ssp119_data : pd.DataFrame
        SSP1-1.9 scenario temperature data with columns for Mean, 5%, and 95% percentiles.
        Index is Year.
    ssp126_data : pd.DataFrame
        SSP1-2.6 scenario temperature data with columns for Mean, 5%, and 95% percentiles.
        Index is Year.
    ssp245_data : pd.DataFrame
        SSP2-4.5 scenario temperature data with columns for Mean, 5%, and 95% percentiles.
        Index is Year.
    ssp370_data : pd.DataFrame
        SSP3-7.0 scenario temperature data with columns for Mean, 5%, and 95% percentiles.
        Index is Year.
    ssp585_data : pd.DataFrame
        SSP5-8.5 scenario temperature data with columns for Mean, 5%, and 95% percentiles.
        Index is Year.
    hist_data : pd.DataFrame
        Historical temperature data with columns for Mean, 5%, and 95% percentiles.
        Index is Year.
    ssp_mapping : dict
        Dictionary mapping SSP scenario names to tuples of (data, color, label).
        Keys are "SSP 1-1.9", "SSP 1-2.6", "SSP 2-4.5", "SSP 3-7.0", "SSP 5-8.5".

    Methods
    -------
    plot_warming_trajectories(warming_level=1.5, ssp="All", width=575, height=300)
        Create interactive visualization of warming trajectories for specified scenarios.

    Examples
    --------
    >>> ipcc_viz = IPCCVisualize()
    >>> plot = ipcc_viz.plot_warming_trajectories(warming_level=2.0, ssp="SSP 2-4.5")
    >>> plot  # Display in Jupyter notebook

    >>> # Plot all scenarios
    >>> plot_all = ipcc_viz.plot_warming_trajectories(warming_level=1.5, ssp="All")

    Notes
    -----
    Temperature changes are relative to the 1850-1900 baseline period. Data is
    reproduced from IPCC AR6 Working Group I Summary for Policymakers Figure 8.

    The SSP scenarios represent different future pathways of societal development:
    - SSP1-1.9: Very low emissions, limiting warming to 1.5°C
    - SSP1-2.6: Low emissions
    - SSP2-4.5: Intermediate emissions
    - SSP3-7.0: High emissions
    - SSP5-8.5: Very high emissions
    """

    def __init__(self):
        """
        Read in data for warming trajectory plots
        """
        self.ssp119_data = read_csv_file(SSP119_FILE, index_col="Year")
        self.ssp126_data = read_csv_file(SSP126_FILE, index_col="Year")
        self.ssp245_data = read_csv_file(SSP245_FILE, index_col="Year")
        self.ssp370_data = read_csv_file(SSP370_FILE, index_col="Year")
        self.ssp585_data = read_csv_file(SSP585_FILE, index_col="Year")
        self.hist_data = read_csv_file(HIST_FILE, index_col="Year")

        # Define SSP mapping
        self.ssp_mapping = {
            "SSP 1-1.9": (self.ssp119_data, "#00a9cf", "SSP1-1.9"),
            "SSP 1-2.6": (self.ssp126_data, "#003466", "SSP1-2.6"),
            "SSP 2-4.5": (self.ssp245_data, "#f69320", "SSP2-4.5"),
            "SSP 3-7.0": (self.ssp370_data, "#df0000", "SSP3-7.0"),
            "SSP 5-8.5": (self.ssp585_data, "#980002", "SSP5-8.5"),
        }

    def plot_warming_trajectories(
        self,
        warming_level: float = 1.5,
        ssp: str | None = None,
        width: int = 575,
        height: int = 300,
    ) -> hv.core.overlay.Overlay:
        """Create visualization of warming trajectories

        Parameters
        ----------
        warming_level : float
            Warming level in degrees Celsius (1.5, 2, 3, or 4)
        ssp : str | None
            Scenario to plot. One of None, "SSP 1-1.9", "SSP 1-2.6", "SSP 2-4.5",
            "SSP 3-7.0", "SSP 5-8.5". If None, plots all scenarios.
        width : int
            Plot width in pixels
        height : int
            Plot height in pixels

        Returns
        -------
        holoviews.core.overlay.Overlay
            Plot object that can be displayed in notebook
        """
        # Default to "All" if None is passed
        if ssp is None:
            ssp = "All"

        # Plot historical data
        plot = self.hist_data.hvplot(
            x="Year",
            y="Mean",
            color="k",
            label="Historical",
            width=width,
            height=height,
        ) * self.hist_data.hvplot.area(
            x="Year",
            y="5%",
            y2="95%",
            alpha=0.1,
            color="k",
            ylabel="°C",
            xlabel="",
            ylim=[-1, 5],
            xlim=[1950, 2100],
        ).opts(
            tools=["pan", "wheel_zoom"]
        )

        # Plot scenarios
        if ssp in self.ssp_mapping:
            # Plot single scenario with details
            data, color, label = self.ssp_mapping[ssp]

            # First add the uncertainty shading
            plot *= data.hvplot.area(
                x="Year", y="5%", y2="95%", alpha=0.2, color=color, label="90% interval"
            )

            # Then plot mean line on top
            plot *= data.hvplot(
                x="Year", y="Mean", color=color, label=label, line_width=2
            )

            # Add intersection lines if scenario crosses warming level
            year_crosses = data.index[data["Mean"] > warming_level]
            if len(year_crosses) > 0:
                year_warmlevel_reached = year_crosses[0]
                # Add dashed line at crossing point
                plot *= hv.VLine(year_warmlevel_reached).opts(
                    color=color, line_dash="dashed", line_width=1, tools=[]
                )
                # Add year text
                plot *= hv.Text(
                    year_warmlevel_reached + 4, 4.5, str(int(year_warmlevel_reached))
                ).opts(
                    text_font_size="8pt", color=color, text_font_style="bold", tools=[]
                )

            # Add uncertainty range lines
            years_95 = data.index[data["95%"] > warming_level]
            years_5 = data.index[data["5%"] > warming_level]

            if len(years_95) > 0 and len(years_5) > 0:
                x_95 = years_95[0]
                x_5 = years_5[0]

                # Add vertical lines
                plot *= hv.VLine(x_95).opts(
                    color=color, line_width=1, line_dash="solid", tools=[]
                )
                plot *= hv.VLine(x_5).opts(
                    color=color, line_width=1, line_dash="solid", tools=[]
                )

                # Add horizontal bar and year range
                yr_rng = x_5 - x_95
                if yr_rng > 0:
                    # Add connecting line
                    plot *= hv.Curve([(x_95, -0.5), (x_5, -0.5)]).opts(
                        color=color, line_width=1, tools=[]
                    )
                    # Add year range label
                    plot *= hv.Text(x_95 + yr_rng / 2, -0.25, f"{int(yr_rng)}yrs").opts(
                        text_font_size="8pt", color=color, tools=[]
                    )

        elif ssp != "All":
            # warn the user that the ssp input is invalid
            raise ValueError(
                f"Invalid ssp value: {ssp}. Must be one of {list(self.ssp_mapping.keys())} or 'All'."
            )

        else:
            # Plot all scenarios without uncertainty
            for data, color, label in self.ssp_mapping.values():
                plot *= data.hvplot(x="Year", y="Mean", color=color, label=label)

        # Add warming level line
        plot *= hv.HLine(warming_level).opts(color="black", line_width=1.0, tools=[])
        plot *= hv.Text(
            1968, warming_level + 0.25, f"{warming_level}°C warming level"
        ).opts(text_font_size="8pt", tools=[])

        # Style the plot
        plot.opts(
            title="Global mean surface temperature change relative to 1850-1900",
            fontsize={"title": 12},
            legend_position="bottom",
            default_tools=[],
        )

        return plot
