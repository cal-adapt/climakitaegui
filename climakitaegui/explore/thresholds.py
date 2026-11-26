"""Backend functions and classes for building the thresholds GUI."""

from collections.abc import Mapping
from typing import Any

import panel as pn
import param
import xarray as xr
from climakitae.core.constants import UNSET
from climakitae.explore.threshold_tools import (
    exceedance_plot_subtitle,
    exceedance_plot_title,
    get_exceedance_count,
)
from climakitae.util.unit_conversions import convert_units

from climakitaegui.core.data_interface import ClimateDataSelection, Select
from climakitaegui.explore.threshold_tools import plot_exceedance_count

# Remove param's parameter descriptions from docstring because
# ANSI escape sequences in them complicate their rendering
param.parameterized.docstring_describe_params = False
# Docstring signatures are also hard to read and therefore removed
param.parameterized.docstring_signature = False


def _retrieve_threshold_data(
    selection: ClimateDataSelection, *, convert: bool = True
) -> dict[str, xr.DataArray]:
    """Retrieve the selected variable for each activity.

    Parameters
    ----------
    selection : ClimateDataSelection
        GUI selection that owns the current ClimateData query.
    convert : bool, default True
        Convert each result to the selected units. Set this to False when the
        caller needs to retain source units for later conversion.

    Returns
    -------
    dict[str, xarray.DataArray]
        Selected variable arrays keyed by activity ID.

    Raises
    ------
    ValueError
        If the retrieval does not match the selected activities.
    KeyError
        If a returned dataset does not contain its selected variable.
    """
    activity_ids = selection.variable_ids_by_activity
    if not activity_ids:
        raise ValueError(
            "Select an available variable before retrieving threshold data."
        )

    results = selection.retrieve()
    if isinstance(results, Mapping) and not isinstance(results, xr.Dataset):
        datasets = results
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
        activity_id = next(iter(activity_ids))
        datasets = {activity_id: results}

    data = {}
    for activity_id, variable_id in activity_ids.items():
        dataset = datasets[activity_id]
        if variable_id not in dataset.data_vars:
            raise KeyError(
                f"Retrieved {activity_id} dataset does not contain "
                f"selected variable {variable_id!r}."
            )
        variable = dataset[variable_id]
        if convert and selection.units is not None:
            variable = convert_units(da=variable, selected_units=selection.units)
        data[activity_id] = variable
    return data


def _convert_threshold_units(
    data: Mapping[str, xr.DataArray], selected_units: str | None
) -> dict[str, xr.DataArray]:
    """Convert each activity's raw variable to the selected display units."""
    if selected_units is None:
        return dict(data)
    return {
        activity_id: convert_units(da=variable, selected_units=selected_units)
        for activity_id, variable in data.items()
    }


def _combine_activity_data(data: Mapping[str, xr.DataArray]) -> xr.DataArray:
    """Combine activity arrays for summary calculations.

    Parameters
    ----------
    data : Mapping[str, xarray.DataArray]
        Data arrays keyed by activity ID.

    Returns
    -------
    xarray.DataArray
        One array, with an activity dimension when results are mixed.
    """
    if not data:
        raise ValueError("No activity data is available.")
    if len(data) == 1:
        return next(iter(data.values()))
    return xr.concat(
        list(data.values()),
        dim=xr.IndexVariable("activity_id", list(data)),
        join="outer",
    )


def _threshold_result_view(
    data: Mapping[str, xr.DataArray],
) -> pn.viewable.Viewable:
    """Create one threshold plot per activity.

    Parameters
    ----------
    data : Mapping[str, xarray.DataArray]
        Threshold results keyed by activity ID.

    Returns
    -------
    panel.viewable.Viewable
        One plot for a single activity, or labeled tabs for multiple activities.

    Raises
    ------
    ValueError
        If there are no results to plot.
    """
    if not data:
        raise ValueError("No threshold results are available to plot.")

    activity_views = [
        (
            activity_id,
            pn.Column(
                exceedance_plot_title(result),
                exceedance_plot_subtitle(result),
                plot_exceedance_count(result),
            ),
        )
        for activity_id, result in data.items()
    ]
    if len(activity_views) == 1:
        return activity_views[0][1]
    return pn.Tabs(*activity_views)


class ThresholdParameters(Select):
    """An object that holds the data options for the thresholds panel.

    Attributes
    ----------
    threshold_direction : str
    threshold_value : float
    duration1_length : int
    duration1_type : str
    period_length : int
    period_type : str
    group_length : int
    group_type : str
    duration2_length : int
    duration2_type : str
    smoothing : str
    num_timesteps : int

    """

    # Define the params (before __init__ so that we can access them during __init__)
    threshold_direction = param.Selector(
        default="above", objects=["above", "below"], label="Direction"
    )
    threshold_value = param.Number(default=0, label="")
    duration1_length = param.Integer(default=1, bounds=(0, None), label="")
    duration1_type = param.Selector(
        default="hour", objects=["year", "month", "day", "hour"], label=""
    )
    period_length = param.Integer(default=1, bounds=(0, None), label="")
    period_type = param.Selector(
        default="year", objects=["year", "month", "day"], label=""
    )
    group_length = param.Integer(default=1, bounds=(0, None), label="")
    group_type = param.Selector(
        default="hour", objects=["year", "month", "day", "hour"], label=""
    )
    duration2_length = param.Integer(default=1, bounds=(0, None), label="")
    duration2_type = param.Selector(
        default="hour", objects=["year", "month", "day", "hour"], label=""
    )
    smoothing = param.Selector(
        default="None", objects=["None", "Running mean"], label="Smoothing"
    )
    num_timesteps = param.Integer(
        default=10, bounds=(0, None), label="Number of timesteps"
    )

    def __init__(self, *args, **params):
        """Initialize time-based threshold controls and their source data."""
        params["approach"] = "Time"
        super().__init__(*args, **params)

        # Selectors defaults
        self.append_historical = False
        self.area_average = "Yes"
        self.resolution = "45 km"
        self.scenario_ssp = ["SSP 3-7.0"]
        self.scenario_historical = []
        self.time_slice = (2020, 2100)
        self.timescale = "hourly"
        self.variable = "Air Temperature at 2m"

        # Location defaults
        self.area_subset = "CA counties"
        self.cached_area = ["Los Angeles County"]

        self._raw_data_by_activity = _retrieve_threshold_data(self, convert=False)
        self._set_threshold_units()

        self.threshold_value = round(self.da.mean().compute().item())
        self.param.threshold_value.label = f"Value (units: {self.units})"

    def _selection_dict(self) -> dict[str, Any]:
        """Leave unit conversion to the GUI after retrieval."""
        selection = super()._selection_dict()
        selection["units"] = None
        return selection

    def _set_threshold_units(self) -> None:
        """Set converted activity data and the combined threshold input."""
        self.data_by_activity = _convert_threshold_units(
            self._raw_data_by_activity, self.units
        )
        self.da = _combine_activity_data(self.data_by_activity)

    # For reloading plot
    reload_plot = param.Action(
        lambda x: x.param.trigger("reload_plot"), label="Reload Plot"
    )

    # For reloading data
    reload_data = param.Action(
        lambda x: x.param.trigger("reload_data"), label="Reload Data"
    )
    changed_loc_and_var = param.Boolean(default=True)
    changed_units = param.Boolean(default=False)

    @param.depends(
        "area_subset",
        "cached_area",
        "variable",
        watch=True,
    )
    def _updated_bool_loc_and_var(self):
        """Update boolean if any changes were made to the location or variable"""
        self.changed_loc_and_var = True

    @param.depends("units", watch=True)
    def _updated_units(self):
        """Update boolean if a change was made to the units"""
        self.changed_units = True

    @param.depends("reload_data", watch=True)
    def _update_data(self):
        """If the button was clicked and the location, variable, or units were
        changed, reload the data from AWS"""
        if self.changed_loc_and_var:
            self._raw_data_by_activity = _retrieve_threshold_data(self, convert=False)
            self.changed_loc_and_var = False
            self.changed_units = True
        if self.changed_units:
            self._set_threshold_units()
            self.threshold_value = round(self.da.mean().compute().item())
            self.param.threshold_value.label = f"Value (units: {self.units})"
            self.changed_units = False

    def transform_data(self):
        """Calculate threshold counts separately for each selected activity.

        Returns
        -------
        dict[str, xarray.DataArray]
            Threshold counts keyed by activity ID.
        """
        return {
            activity_id: get_exceedance_count(
                variable,
                threshold_value=self.threshold_value,
                threshold_direction=self.threshold_direction,
                duration1=(self.duration1_length, self.duration1_type),
                period=(self.period_length, self.period_type),
                groupby=(self.group_length, self.group_type),
                duration2=(self.duration2_length, self.duration2_type),
                smoothing=(
                    self.num_timesteps if self.smoothing == "Running mean" else UNSET
                ),
            )
            for activity_id, variable in self.data_by_activity.items()
        }

    @param.depends("reload_plot", "reload_data", watch=False)
    def view(self):
        try:
            to_plot = self.transform_data()
            result_view = _threshold_result_view(to_plot)
        except Exception as e:
            # Display any raised Errors (instead of plotting) if any of the
            # user specifications are incompatible or not yet implemented.
            return e
        return pn.Column(
            pn.widgets.Button.from_param(
                self.param.reload_plot, button_type="primary", width=150, height=30
            ),
            result_view,
        )

    @param.depends("smoothing")
    def smoothing_card(self):
        """A reactive panel card used by _exceedance_visualize that only
        displays the num_timesteps option if smoothing is selected."""
        if self.smoothing != "None":
            smooth_row = pn.Row(
                self.param.smoothing, self.param.num_timesteps, width=375
            )
        else:
            smooth_row = pn.Row(self.param.smoothing, width=375)
        return pn.Card(
            smooth_row,
            title="Smoothing",
            collapsible=False,
            styles={
                "header_background": "lightgrey",
                "border-radius": "5px",
                "border": "2px solid black",
                "margin": "10px",
            },
        )

    @param.depends("duration1_length", "duration1_type", watch=False)
    def group_row(self):
        """A reactive row for duration2 options that updates if group is updated"""
        self.group_length = self.duration1_length
        self.group_type = self.duration1_type
        return pn.Row(
            pn.widgets.IntInput.from_param(self.param.group_length, width=200),
            pn.widgets.Select.from_param(self.param.group_type, width=100),
            width=375,
        )

    @param.depends("group_length", "group_type", watch=False)
    def duration2_row(self):
        """A reactive row for duration2 options that updates if group is updated"""
        self.duration2_length = self.group_length
        self.duration2_type = self.group_type
        return pn.Row(
            pn.widgets.IntInput.from_param(self.param.duration2_length, width=200),
            pn.widgets.Select.from_param(self.param.duration2_type, width=100),
            width=375,
        )


def _exceedance_visualize(choices: ThresholdParameters, option: int = 1) -> pn.Column:
    """Uses holoviz 'panel' library to display the parameters and view defined for
    exploring exceedance.

    Parameters
    ----------
    choices : ThresholdParameters
    option : int

    Returns
    -------
    pn.Column

    """

    match option:
        case 1:
            plot_card = choices.view
        case 2:
            # For show: potential option to display multiple tabs if we want to
            # build this out as a broader GUI app for all threshold tools
            plot_card = pn.Tabs(
                ("Event counts", choices.view),
                ("Return values", pn.Row()),
                ("Return periods", pn.Row()),
            )
        case _:
            raise ValueError("Unknown option")

    options_card = pn.Card(
        # Threshold value and direction
        pn.Row(
            pn.widgets.Select.from_param(choices.param.threshold_direction, width=150),
            pn.widgets.FloatInput.from_param(
                choices.param.threshold_value, step=0.1, width=150
            ),
            width=375,
        ),
        # DURATION 1
        "I'm interested in extreme conditions that last for . . .",
        pn.Row(
            pn.widgets.IntInput.from_param(choices.param.duration1_length, width=200),
            pn.widgets.Select.from_param(choices.param.duration1_type, width=100),
            width=375,
        ),
        pn.layout.Divider(margin=(-10, 0, -10, 0)),
        # PERIOD
        "Show me a timeseries of the number of occurences every . . .",
        pn.Row(
            pn.widgets.IntInput.from_param(choices.param.period_length, width=200),
            pn.widgets.Select.from_param(choices.param.period_type, width=100),
            width=375,
        ),
        "Examples: for an annual timeseries, select '1-year'. For a seasonal timeseries, select '3-month'.",
        pn.layout.Divider(margin=(-10, 0, -10, 0)),
        # GROUP
        "Optional aggregation: I'm interested in the number of ___ that contain at least one occurance.",
        choices.group_row,
        # DURATION 2
        "After aggregation, I'm interested in occurances that last for . . .",
        choices.duration2_row,
        title="Threshold event options",
        collapsible=False,
        styles={
            "header_background": "lightgrey",
            "border-radius": "5px",
            "border": "2px solid black",
            "margin": "10px",
        },
    )

    exceedance_count_panel = pn.Column(
        pn.Spacer(width=15),
        pn.Row(
            pn.Column(options_card, choices.smoothing_card, width=375),
            pn.Spacer(width=15),
            pn.Column(plot_card),
        ),
    )
    return exceedance_count_panel


def thresholds_visualize(self, option: int = 1) -> pn.Column:
    """Function for constructing and displaying the explore.thresholds() panel.

    Parameters
    ----------
    option : int

    Returns
    -------
    pn.Column

    """
    _first_row_height = 350

    data_options_card = pn.Card(
        pn.Row(
            pn.Column(
                pn.widgets.Select.from_param(
                    self.param.variable, name="Data variable", width=225
                ),
                pn.widgets.RadioButtonGroup.from_param(self.param.units),
                pn.widgets.StaticText.from_param(
                    self.param.extended_description, name=""
                ),
                pn.widgets.Button.from_param(
                    self.param.reload_data,
                    button_type="primary",
                    width=150,
                    height=30,
                ),
                width=250,
            ),
            pn.Column(
                pn.widgets.Select.from_param(
                    self.param.area_subset, name="Subset the data by...", width=225
                ),
                pn.widgets.MultiChoice.from_param(
                    self.param.cached_area,
                    name="Location selection",
                    options=list(self.param.cached_area.objects),
                    placeholder="Type a location name",
                    width=225,
                ),
                width=250,
            ),
            pn.Column(self.map_view, width=300),
        ),
        title="Data Options",
        collapsible=False,
        width=800,
        height=_first_row_height,
        styles={
            "header_background": "lightgrey",
            "border-radius": "5px",
            "border": "2px solid black",
            "margin": "10px",
        },
    )

    _thresholds_tool_description = (
        "Select a variable of interest, variable units,"
        " and region of interest to the left. Then, use the dropdowns below to"
        " define the extreme event you are interested in. After clicking"
        " 'Reload Plot', the plot on the lower right will show event frequencies"
        " across different simulations. You can also explore how these"
        " frequencies change under different global emissions scenarios. Save a"
        " plot to come back to later by putting your cursor over the lower right"
        " and clicking the save icon."
    )

    description_box = pn.Card(
        pn.Row(
            pn.Column(_thresholds_tool_description),
            width=375,
        ),
        title="About this tool",
        collapsible=False,
        width=400,
        height=_first_row_height,
        styles={
            "header_background": "lightgrey",
            "border-radius": "5px",
            "border": "2px solid black",
            "margin": "10px",
        },
    )

    plot_panel = _exceedance_visualize(self, option)  # display the holoviz panel
    return pn.Column(pn.Row(data_options_card, description_box), pn.Row(plot_panel))
