"""Serve a session-isolated browser interface for ClimateData retrieval."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

import panel as pn
import xarray as xr

from climakitaegui.core.data_interface import Select


def _summarize_results(results: Mapping[str, xr.Dataset]) -> dict[str, Any]:
    """Return small metadata summaries without computing lazy arrays."""
    return {
        activity_id: {
            "dimensions": dict(dataset.sizes),
            "variables": list(dataset.data_vars),
        }
        for activity_id, dataset in results.items()
    }


def create_app(
    selection_factory: Callable[[], Select] = Select,
) -> pn.Column:
    """Build one browser app and ClimateData selection for the current session."""
    selection = selection_factory()
    selection_view = selection.show(retrieve_button=False)
    submit_button = pn.widgets.Button(
        name="Retrieve data",
        button_type="primary",
    )
    cancel_button = pn.widgets.Button(
        name="Request cancellation",
        button_type="warning",
        disabled=True,
    )
    status = pn.pane.Markdown("Ready.")
    result_view = pn.Column()
    periodic_callback = None

    def finish_retrieval() -> None:
        """Update this browser session after its retrieval job completes."""
        nonlocal periodic_callback
        if periodic_callback is not None:
            periodic_callback.stop()
        submit_button.disabled = False
        cancel_button.disabled = True

        if selection.retrieval_status == "succeeded" and not selection.result_is_stale:
            status.object = "Retrieval complete."
            result_view.objects = [
                pn.pane.JSON(_summarize_results(selection.results), depth=2)
            ]
        elif selection.retrieval_status == "failed":
            error = selection.retrieval_error or selection.retrieval_message
            status.object = f"Retrieval failed: {error}"
        elif selection.retrieval_status == "cancelled":
            status.object = "Retrieval cancelled."
        elif selection.retrieval_status == "stale":
            status.object = "The selection changed. The earlier result was discarded."
        else:
            status.object = selection.retrieval_message or "Retrieval stopped."

    def check_retrieval() -> None:
        """Poll the selection status without blocking the browser event loop."""
        if selection.retrieval_status != "running":
            finish_retrieval()

    periodic_callback = pn.state.add_periodic_callback(
        check_retrieval,
        period=500,
        start=False,
    )

    def submit_retrieval(_: Any) -> None:
        """Start asynchronous retrieval and report expected input errors."""
        try:
            selection.submit()
        except (RuntimeError, ValueError) as error:
            status.object = f"Retrieval could not start: {error}"
            return

        result_view.objects = []
        status.object = "ClimateData retrieval is running."
        submit_button.disabled = True
        cancel_button.disabled = False
        periodic_callback.start()

    def cancel_retrieval(_: Any) -> None:
        """Request cancellation and keep the status poll active."""
        selection.cancel()
        status.object = "Cancellation requested. Backend work may continue."

    submit_button.on_click(submit_retrieval)
    cancel_button.on_click(cancel_retrieval)

    def close_session(_: Any) -> None:
        """Stop the poll and close data sessions when the browser disconnects."""
        periodic_callback.stop()
        selection.close()

    pn.state.on_session_destroyed(close_session)
    return pn.Column(
        "# Cal-Adapt Analytics Engine",
        "Select climate data, then retrieve it without blocking this page.",
        selection_view,
        pn.Row(submit_button, cancel_button),
        status,
        result_view,
    )


def main() -> None:
    """Start the local browser app."""
    pn.serve(create_app, address="127.0.0.1", port=5006, show=True)
