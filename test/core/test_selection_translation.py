"""Tests for ClimateData selector query translation."""

from climakitaegui.core.data_interface import _build_queries


class TestSelectionTranslation:
    """Test translation from GUI selections to per-activity queries."""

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

