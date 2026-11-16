"""Tests for the GUI-owned ClimateData session."""

import copy
import threading
from unittest.mock import patch

import pytest
import xarray as xr

from climakitaegui.core.climate_data import ClimateDataSession


class FakeClimateData:
    """Provide an isolated stand-in for the public ClimateData interface."""

    def __init__(self, verbosity):
        """Create an empty query."""
        self.query = {}
        self.started = None
        self.release = None
        self.executed_query = None
        self.result_to_return = xr.Dataset({"tasmax": ("time", [1.0])})

    def copy_query(self):
        """Return the public query copy used by the adapter."""
        return self.query.copy()

    def reset(self):
        """Reset this client's query."""
        self.query.clear()

    def catalog(self, value):
        """Set the catalog query field."""
        self.query["catalog"] = value
        return self

    def activity_id(self, value):
        """Set the activity query field."""
        self.query["activity_id"] = value
        return self

    def variable_id(self, value):
        """Set the variable query field."""
        self.query["variable_id"] = value
        return self

    def station_id(self, value):
        """Set the station query field."""
        self.query["station_id"] = value
        return self

    def network_id(self, value):
        """Set the network query field."""
        self.query["network_id"] = value
        return self

    def processes(self, value):
        """Set the processes query field."""
        self.query["processes"] = value.copy()
        return self

    def get(self):
        """Return data and reset this worker client's query."""
        self.executed_query = copy.deepcopy(self.query)
        if self.started is not None:
            self.started.set()
        if self.release is not None:
            self.release.wait(timeout=5)
        self.query.clear()
        return self.result_to_return


class TestClimateDataSession:
    """Test persistent selection and isolated execution behavior."""

    def test_submission_preserves_selection_when_worker_get_resets_query(self):
        """Keep the session selection after a worker executes ``get``."""
        completed = threading.Event()

        def dispatch(callback):
            """Run the completion update and signal the test."""
            callback()
            completed.set()

        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=lambda field, query: ["cadcat"],
            dispatch=dispatch,
        )
        session.set_selections({"catalog": "cadcat"})

        session.submit()

        assert completed.wait(timeout=5)
        assert session.selection == {"catalog": "cadcat"}
        assert session.status == "succeeded"
        assert isinstance(session.result, xr.Dataset)

    def test_default_completion_uses_panel_session_scheduler(self):
        """Schedule state updates through Panel when no dispatcher is supplied."""
        completed = threading.Event()
        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=lambda field, query: ["cadcat"],
        )
        session.set_selections({"catalog": "cadcat"})

        with patch(
            "panel.state.execute",
            side_effect=lambda callback: (callback(), completed.set()),
        ) as execute:
            session.submit()

            assert completed.wait(timeout=5)

        execute.assert_called_once()
        assert session.status == "succeeded"

    def test_execution_uses_deep_snapshot_after_selection_changes(self):
        """Isolate nested process values from later selection changes."""
        started = threading.Event()
        release = threading.Event()
        completed = threading.Event()
        clients = []

        def backend_factory(verbosity):
            """Create a worker client that pauses during retrieval."""
            client = FakeClimateData(verbosity)
            if clients:
                client.started = started
                client.release = release
            clients.append(client)
            return client

        session = ClimateDataSession(
            backend_factory=backend_factory,
            option_provider=lambda field, query: ["cadcat"],
            dispatch=lambda callback: (callback(), completed.set()),
        )
        original_processes = {"clip": {"boundaries": ["Alameda"]}}
        session.set_selections({"catalog": "cadcat", "processes": original_processes})
        job_id = session.submit()
        assert job_id
        assert started.wait(timeout=5)

        original_processes["clip"]["boundaries"].append("Contra Costa")
        replacement_processes = {"clip": {"boundaries": ["San Francisco"]}}
        session.set_selections({"processes": replacement_processes})
        release.set()

        assert completed.wait(timeout=5)
        assert clients[1].executed_query["processes"] == {
            "clip": {"boundaries": ["Alameda"]}
        }
        assert session.selection["processes"] == replacement_processes
        assert session.status == "idle"
        assert "earlier selection" in session.message

    def test_upstream_change_clears_invalid_dependent_selection(self):
        """Clear a variable that is not valid for the new activity."""

        def options(field, query):
            """Return controlled options for the current upstream values."""
            if field == "catalog":
                return ["cadcat"]
            if field == "activity_id":
                return ["WRF", "LOCA2"] if query.get("catalog") == "cadcat" else []
            if field == "variable_id":
                return {"WRF": ["t2max"], "LOCA2": ["tasmax"]}.get(
                    query.get("activity_id"), []
                )
            return []

        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=options,
        )
        session.set_selections(
            {
                "catalog": "cadcat",
                "activity_id": "WRF",
                "variable_id": "t2max",
            }
        )

        session.set_selections({"activity_id": "LOCA2"})

        assert session.selection == {
            "catalog": "cadcat",
            "activity_id": "LOCA2",
        }
        assert "variable_id" in session.message

    def test_network_change_clears_station_outside_selected_network(self):
        """Filter station options by the selected HDP network."""

        def options(field, query):
            """Return station options for a selected network."""
            if field == "network_id":
                return ["network-a", "network-b"]
            if field == "station_id":
                return {
                    "network-a": ["station-a"],
                    "network-b": ["station-b"],
                }.get(query.get("network_id"), [])
            return []

        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=options,
        )
        session.set_selections({"network_id": "network-a", "station_id": ["station-a"]})

        session.set_selections({"network_id": "network-b"})

        assert session.selection == {"network_id": "network-b"}
        assert "station_id" in session.message

    def test_non_hdp_catalog_clears_network_and_station_selections(self):
        """Remove HDP fields when the selected catalog does not support them."""

        def options(field, query):
            """Return HDP options only for the HDP catalog."""
            if field == "catalog":
                return ["hdp", "cadcat"]
            if field == "network_id" and query.get("catalog") in (None, "hdp"):
                return ["network-a"]
            if (
                field == "station_id"
                and query.get("catalog") == "hdp"
                and query.get("network_id") == "network-a"
            ):
                return ["station-a"]
            return []

        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=options,
        )
        session.set_selections(
            {
                "catalog": "hdp",
                "network_id": "network-a",
                "station_id": ["station-a"],
            }
        )

        session.set_selections({"catalog": "cadcat"})

        assert session.selection == {"catalog": "cadcat"}
        assert "network_id" in session.message
        assert "station_id" in session.message

    def test_multiple_hdp_networks_are_rejected(self):
        """Require one HDP network because the backend supports one at a time."""
        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=lambda field, query: ["network-a", "network-b"],
        )

        with pytest.raises(ValueError, match="exactly one network_id"):
            session.set_selections({"network_id": ["network-a", "network-b"]})

        assert session.selection == {}

    def test_none_result_sets_an_explicit_failure_state(self):
        """Report a missing backend result as a failed retrieval."""
        completed = threading.Event()
        clients = []

        def backend_factory(verbosity):
            """Return no data from the worker client."""
            client = FakeClimateData(verbosity)
            if clients:
                client.result_to_return = None
            clients.append(client)
            return client

        session = ClimateDataSession(
            backend_factory=backend_factory,
            option_provider=lambda field, query: ["cadcat"],
            dispatch=lambda callback: (callback(), completed.set()),
        )
        session.set_selections({"catalog": "cadcat"})

        session.submit()

        assert completed.wait(timeout=5)
        assert session.status == "failed"
        assert session.result is None
        assert "returned no data" in session.error

    def test_unknown_query_fields_are_rejected_without_state_change(self):
        """Reject unknown fields instead of dropping them."""
        session = ClimateDataSession(backend_factory=FakeClimateData)

        with pytest.raises(ValueError, match="Unsupported query fields"):
            session.set_selections({"unknown_field": "value"})

        assert session.selection == {}

    def test_clear_selection_removes_only_the_requested_field(self):
        """Clear one field and preserve other authoritative values."""
        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=lambda field, query: ["cadcat", "WRF"],
        )
        session.set_selections({"catalog": "cadcat", "activity_id": "WRF"})

        session.clear_selection("activity_id")

        assert session.selection == {"catalog": "cadcat"}

    def test_duplicate_active_submission_is_rejected(self):
        """Allow only one active retrieval for a session."""
        started = threading.Event()
        release = threading.Event()
        completed = threading.Event()
        clients = []

        def backend_factory(verbosity):
            """Pause the worker client until the duplicate check completes."""
            client = FakeClimateData(verbosity)
            if clients:
                client.started = started
                client.release = release
            clients.append(client)
            return client

        session = ClimateDataSession(
            backend_factory=backend_factory,
            option_provider=lambda field, query: ["cadcat"],
            dispatch=lambda callback: (callback(), completed.set()),
        )
        session.set_selections({"catalog": "cadcat"})
        session.submit()
        assert started.wait(timeout=5)

        with pytest.raises(RuntimeError, match="already active"):
            session.submit()

        release.set()
        assert completed.wait(timeout=5)

    def test_cancelled_worker_result_is_rejected(self):
        """Discard a result when backend work ends after cancellation."""
        started = threading.Event()
        release = threading.Event()
        completed = threading.Event()
        clients = []

        def backend_factory(verbosity):
            """Pause the worker client until cancellation is recorded."""
            client = FakeClimateData(verbosity)
            if clients:
                client.started = started
                client.release = release
            clients.append(client)
            return client

        session = ClimateDataSession(
            backend_factory=backend_factory,
            option_provider=lambda field, query: ["cadcat"],
            dispatch=lambda callback: (callback(), completed.set()),
        )
        session.set_selections({"catalog": "cadcat"})
        session.submit()
        assert started.wait(timeout=5)

        assert session.cancel() is False
        release.set()

        assert completed.wait(timeout=5)
        assert session.status == "cancelled"
        assert session.result is None

    def test_sessions_keep_selections_and_diagnostics_separate(self):
        """Do not share selection or error state between sessions."""
        completed = [threading.Event(), threading.Event()]

        def backend_factory(result):
            """Build a backend factory with one fixed worker result."""

            def create_client(verbosity):
                """Create one independent fake backend client."""
                client = FakeClimateData(verbosity)
                client.result_to_return = result
                return client

            return create_client

        sessions = [
            ClimateDataSession(
                backend_factory=backend_factory(None),
                option_provider=lambda field, query: ["first", "second"],
                dispatch=lambda callback: (callback(), completed[0].set()),
            ),
            ClimateDataSession(
                backend_factory=backend_factory(
                    xr.Dataset({"tasmax": ("time", [2.0])})
                ),
                option_provider=lambda field, query: ["first", "second"],
                dispatch=lambda callback: (callback(), completed[1].set()),
            ),
        ]
        sessions[0].set_selections({"catalog": "first"})
        sessions[1].set_selections({"catalog": "second"})

        sessions[0].submit()
        sessions[1].submit()

        assert all(event.wait(timeout=5) for event in completed)
        assert sessions[0].selection == {"catalog": "first"}
        assert sessions[1].selection == {"catalog": "second"}
        assert sessions[0].status == "failed"
        assert sessions[0].error
        assert sessions[1].status == "succeeded"
        assert sessions[1].error == ""

    def test_selection_change_keeps_previous_result_marked_stale(self):
        """Retain old results but mark them stale after a selection change."""
        completed = threading.Event()
        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=lambda field, query: ["first", "second"],
            dispatch=lambda callback: (callback(), completed.set()),
        )
        session.set_selections({"catalog": "first"})
        session.submit()
        assert completed.wait(timeout=5)
        previous_result = session.result

        session.set_selections({"catalog": "second"})

        assert session.result is previous_result
        assert session.result_is_stale is True

    def test_execution_uses_explicit_station_and_network_setters(self):
        """Preserve station fields that backend load_query omits."""
        completed = threading.Event()
        clients = []

        def backend_factory(verbosity):
            """Record the worker query after public setters run."""
            client = FakeClimateData(verbosity)
            clients.append(client)
            return client

        session = ClimateDataSession(
            backend_factory=backend_factory,
            option_provider=lambda field, query: {
                "network_id": ["ASOSAWOS"],
                "station_id": ["KSAC"],
            }.get(field, ["cadcat"]),
            dispatch=lambda callback: (callback(), completed.set()),
        )
        session.set_selections({"network_id": "ASOSAWOS", "station_id": ["KSAC"]})

        session.submit()

        assert completed.wait(timeout=5)
        assert clients[1].executed_query == {
            "network_id": "ASOSAWOS",
            "station_id": ["KSAC"],
        }

    def test_synchronous_retrieval_preserves_selection(self):
        """Keep notebook query state after synchronous ClimateData retrieval."""
        session = ClimateDataSession(
            backend_factory=FakeClimateData,
            option_provider=lambda field, query: ["cadcat"],
        )
        session.set_selections({"catalog": "cadcat"})

        result = session.retrieve()

        assert isinstance(result, xr.Dataset)
        assert session.selection == {"catalog": "cadcat"}
        assert session.status == "succeeded"


class TestClimateDataResultNormalization:
    """Test explicit normalization of backend result shapes."""

    def test_normalize_result_preserves_named_arrays_and_mapping_keys(self):
        """Convert each named DataArray without dropping metadata or keys."""
        data_array = xr.DataArray(
            [1.0, 2.0],
            dims="time",
            name="tasmax",
            attrs={"units": "K"},
        )
        dataset = ClimateDataSession.normalize_result(data_array)

        assert list(dataset.data_vars) == ["tasmax"]
        assert dataset["tasmax"].attrs["units"] == "K"

        results = ClimateDataSession.normalize_result(
            {"wrf": dataset, "loca2": data_array}
        )
        assert list(results) == ["wrf", "loca2"]
        assert list(results["loca2"].data_vars) == ["tasmax"]

    def test_normalize_result_rejects_empty_and_unsupported_results(self):
        """Report missing, empty, unnamed, and unsupported backend results."""
        with pytest.raises(ValueError, match="returned no data"):
            ClimateDataSession.normalize_result(None)
        with pytest.raises(ValueError, match="empty result mapping"):
            ClimateDataSession.normalize_result({})
        with pytest.raises(ValueError, match="empty dataset"):
            ClimateDataSession.normalize_result(xr.Dataset())
        with pytest.raises(ValueError, match="variable name"):
            ClimateDataSession.normalize_result(xr.DataArray([1.0]))
        with pytest.raises(TypeError, match="Unsupported ClimateData result"):
            ClimateDataSession.normalize_result("not a dataset")
        with pytest.raises(TypeError, match="Unsupported result"):
            ClimateDataSession.normalize_result({"wrf": "not a dataset"})
