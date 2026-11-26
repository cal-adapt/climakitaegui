"""Tests for the per-session browser application."""

import panel as pn
import xarray as xr

from climakitaegui.browser import create_app, main


class FakePeriodicCallback:
    """Store a periodic callback for direct test control."""

    def __init__(self, callback):
        """Store the callback function."""
        self.callback = callback
        self.running = False

    def start(self):
        """Mark the callback as active."""
        self.running = True

    def stop(self):
        """Mark the callback as inactive."""
        self.running = False


class FakeSelection:
    """Provide the selection interface used by the browser app."""

    def __init__(self):
        """Create a selection with one lazy test result."""
        self.retrieval_status = "idle"
        self.retrieval_error = ""
        self.retrieval_message = ""
        self.result_is_stale = False
        self.results = {}
        self.submit_count = 0
        self.closed = False

    def show(self, retrieve_button=True):
        """Return a Panel view and record whether a retrieval button was requested."""
        self.retrieve_button = retrieve_button
        return pn.pane.Markdown("Selection")

    def submit(self):
        """Record a retrieval request."""
        self.submit_count += 1
        self.retrieval_status = "running"

    def cancel(self):
        """Accept a cancellation request."""
        return {"WRF": False}

    def close(self):
        """Record session cleanup."""
        self.closed = True


def test_browser_app_submits_polls_and_closes_session(monkeypatch):
    """Submit without blocking, show metadata, and close on disconnect."""
    selection = FakeSelection()
    callbacks = []
    periodic_callbacks = []

    def add_periodic_callback(callback, *, period, start):
        """Return a controllable callback for the app."""
        periodic = FakePeriodicCallback(callback)
        periodic_callbacks.append(periodic)
        assert period == 500
        assert start is False
        return periodic

    monkeypatch.setattr(pn.state, "add_periodic_callback", add_periodic_callback)
    monkeypatch.setattr(
        pn.state,
        "on_session_destroyed",
        lambda callback: callbacks.append(callback),
    )

    app = create_app(selection_factory=lambda: selection)
    assert selection.retrieve_button is False
    submit_button = next(
        button
        for button in app.select(pn.widgets.Button)
        if button.name == "Retrieve data"
    )
    submit_button.clicks += 1

    assert selection.submit_count == 1
    assert periodic_callbacks[0].running

    selection.retrieval_status = "succeeded"
    selection.results = {"WRF": xr.Dataset({"tasmax": (("time",), [1.0, 2.0])})}
    periodic_callbacks[0].callback()

    assert not periodic_callbacks[0].running
    assert any(
        pane.object == "Retrieval complete." for pane in app.select(pn.pane.Markdown)
    )
    assert callbacks
    callbacks[0](None)
    assert selection.closed


def test_browser_app_displays_submission_errors(monkeypatch):
    """Show invalid query errors instead of leaving the page without feedback."""

    class InvalidSelection(FakeSelection):
        """Raise an expected validation error when retrieval starts."""

        def submit(self):
            """Reject a query with no selected variable."""
            raise ValueError("Select an available variable before retrieval.")

    selection = InvalidSelection()
    monkeypatch.setattr(
        pn.state,
        "add_periodic_callback",
        lambda callback, period, start: FakePeriodicCallback(callback),
    )
    monkeypatch.setattr(pn.state, "on_session_destroyed", lambda callback: None)

    app = create_app(selection_factory=lambda: selection)
    submit_button = next(
        button
        for button in app.select(pn.widgets.Button)
        if button.name == "Retrieve data"
    )
    submit_button.clicks += 1

    assert any(
        pane.object
        == "Retrieval could not start: Select an available variable before retrieval."
        for pane in app.select(pn.pane.Markdown)
    )


def test_main_serves_the_per_session_app_factory(monkeypatch):
    """Pass the app factory to Panel so each browser session gets new state."""
    calls = []

    def serve(app_factory, **kwargs):
        """Record the app and server options."""
        calls.append((app_factory, kwargs))

    monkeypatch.setattr(pn, "serve", serve)

    main()

    assert calls == [
        (
            create_app,
            {"address": "127.0.0.1", "port": 5006, "show": True},
        )
    ]
