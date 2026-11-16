"""Own persistent ClimateData selections and isolated retrieval jobs."""

from __future__ import annotations

import copy
import threading
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import param
import xarray as xr

_QUERY_SETTERS = {
    "catalog": "catalog",
    "installation": "installation",
    "activity_id": "activity_id",
    "institution_id": "institution_id",
    "source_id": "source_id",
    "experiment_id": "experiment_id",
    "table_id": "table_id",
    "grid_label": "grid_label",
    "variable_id": "variable_id",
    "station_id": "station_id",
    "network_id": "network_id",
    "processes": "processes",
}
_OPTION_ORDER = (
    "catalog",
    "installation",
    "activity_id",
    "institution_id",
    "source_id",
    "experiment_id",
    "table_id",
    "grid_label",
    "variable_id",
    "network_id",
    "station_id",
)
_MAX_WORKERS = 4
_EXECUTOR = ThreadPoolExecutor(
    max_workers=_MAX_WORKERS, thread_name_prefix="climakitae-gui"
)
_WORKER_SLOTS = threading.BoundedSemaphore(_MAX_WORKERS)


def _create_climate_data(*, verbosity: int) -> Any:
    """Create a ClimateData instance without importing it during module load."""
    from climakitae.new_core.user_interface import ClimateData

    return ClimateData(verbosity=verbosity)


def _create_dataset_factory() -> Any:
    """Create the public DatasetFactory used for option lookup."""
    from climakitae.new_core.dataset_factory import DatasetFactory

    return DatasetFactory()


def _dispatch_with_panel(callback: Callable[[], None]) -> None:
    """Schedule a completion callback through Panel's session state."""
    import panel as pn

    pn.state.execute(callback)


@dataclass
class _ExecutionJob:
    """Store the immutable inputs and status for one retrieval."""

    job_id: str
    revision: int
    query: dict[str, Any]
    future: Future | None = None
    cancelled: bool = False


class ClimateDataSession(param.Parameterized):
    """Store one session's selection and isolated retrieval state.

    Parameters
    ----------
    backend_factory : callable, optional
        Factory for ClimateData instances. The default uses the released
        ClimateData interface with fixed, silent logging.
    option_provider : callable, optional
        Function that returns valid values for a query field and query filter.
        The default uses public DatasetFactory option methods.
    dispatch : callable, optional
        Function that schedules a completion callback on the owning UI thread.
        The default uses Panel's session-aware callback scheduler.

    """

    selection_revision = param.Integer(default=0, bounds=(0, None))
    result_revision = param.Integer(default=-1)
    status = param.Selector(
        default="idle",
        objects=["idle", "running", "cancelling", "succeeded", "failed", "cancelled"],
    )
    message = param.String(default="")
    error = param.String(default="")
    result = param.Parameter(default=None, allow_None=True)
    result_is_stale = param.Boolean(default=False)

    def __init__(
        self,
        *,
        backend_factory: Callable[..., Any] | None = None,
        option_provider: (
            Callable[[str, Mapping[str, Any]], Sequence[str]] | None
        ) = None,
        dispatch: Callable[[Callable[[], None]], None] | None = None,
        **params: Any,
    ) -> None:
        """Create a session with independent query and display state."""
        super().__init__(**params)
        self._backend_factory = backend_factory or _create_climate_data
        self._option_provider = option_provider
        self._dispatch = dispatch if dispatch is not None else _dispatch_with_panel
        self._option_factory = None
        self._client = self._backend_factory(verbosity=-2)
        self._lock = threading.RLock()
        self._active_job: _ExecutionJob | None = None
        self._closed = False

    @property
    def selection(self) -> dict[str, Any]:
        """Return a deep copy of the authoritative ClimateData selection."""
        with self._lock:
            return self._read_selection()

    def options(self, field: str) -> list[str]:
        """Return options for a field, filtered by the current selection."""
        if field not in _QUERY_SETTERS or field == "processes":
            raise ValueError(f"Unsupported option field: {field}")
        query = self.selection
        query.pop(field, None)
        return self._get_options(field, query)

    def set_selections(self, changes: Mapping[str, Any]) -> None:
        """Apply validated changes and clear invalid dependent selections."""
        if not isinstance(changes, Mapping):
            raise TypeError("Selection changes must be a mapping.")
        if not changes:
            return

        unknown = set(changes) - set(_QUERY_SETTERS)
        if unknown:
            raise ValueError(f"Unsupported query fields: {sorted(unknown)}")
        if any(value is None for value in changes.values()):
            raise ValueError("Use clear_selection() to remove a query field.")
        if "network_id" in changes:
            networks = changes["network_id"]
            if isinstance(networks, (list, tuple)) and len(networks) != 1:
                raise ValueError("Select exactly one network_id.")

        with self._lock:
            previous = self._read_selection()
            candidate = copy.deepcopy(previous)
            candidate.update(copy.deepcopy(dict(changes)))
            cleared = self._clear_invalid_dependents(candidate, set(changes))
            self._replace_selection(candidate, previous)
            self.selection_revision += 1
            self.result_is_stale = self.result is not None
            self.error = ""
            if cleared:
                self.message = (
                    "Cleared invalid dependent selections: " + ", ".join(cleared) + "."
                )
            elif self._active_job is not None:
                self.message = (
                    "Selection changed. Results from the earlier selection "
                    "will be discarded."
                )
            else:
                self.message = "Selection updated."

    def clear_selection(self, field: str) -> None:
        """Remove one supported field while preserving other selections."""
        if field not in _QUERY_SETTERS:
            raise ValueError(f"Unsupported query field: {field}")

        with self._lock:
            previous = self._read_selection()
            if field not in previous:
                return
            candidate = copy.deepcopy(previous)
            del candidate[field]
            self._replace_selection(candidate, previous)
            self.selection_revision += 1
            self.result_is_stale = self.result is not None
            self.error = ""
            self.message = f"Cleared selection: {field}."

    def submit(self) -> str:
        """Submit a deep query snapshot to a bounded worker pool."""
        with self._lock:
            if self._closed:
                raise RuntimeError("This ClimateData session is closed.")
            if self._active_job is not None:
                raise RuntimeError("A retrieval is already active for this session.")

            query = self._read_selection()
            if not _WORKER_SLOTS.acquire(blocking=False):
                raise RuntimeError("All ClimateData retrieval workers are busy.")

            job = _ExecutionJob(
                job_id=uuid4().hex,
                revision=self.selection_revision,
                query=copy.deepcopy(query),
            )
            self._active_job = job
            self.status = "running"
            self.error = ""
            self.message = "ClimateData retrieval is running."
            try:
                job.future = _EXECUTOR.submit(self._execute, job.query)
            except Exception as exc:
                _WORKER_SLOTS.release()
                self._active_job = None
                self.status = "failed"
                self.error = str(exc) or type(exc).__name__
                self.message = "ClimateData retrieval could not start."
                raise
            job.future.add_done_callback(lambda future: self._worker_done(job, future))
            return job.job_id

    def retrieve(self) -> xr.Dataset | dict[str, xr.Dataset]:
        """Retrieve the current selection synchronously.

        This method supports notebook use. Panel callbacks must use ``submit``
        so the UI thread does not wait for backend retrieval.

        Returns
        -------
        xr.Dataset or dict[str, xr.Dataset]
            Validated lazy result for the current query.

        Raises
        ------
        RuntimeError
            If the session is closed, a job is active, or the selection changes
            before retrieval completes.
        """
        with self._lock:
            if self._closed:
                raise RuntimeError("This ClimateData session is closed.")
            if self._active_job is not None:
                raise RuntimeError("A retrieval is already active for this session.")
            query = copy.deepcopy(self._read_selection())
            revision = self.selection_revision
            self.status = "running"
            self.error = ""
            self.message = "ClimateData retrieval is running."

        try:
            result = self._execute(query)
        except Exception as exc:
            with self._lock:
                if revision == self.selection_revision and not self._closed:
                    self.status = "failed"
                    self.error = str(exc) or type(exc).__name__
                    self.message = "ClimateData retrieval failed."
            raise

        with self._lock:
            if self._closed:
                self.status = "cancelled"
                self.message = "Retrieval completed after the session closed."
                raise RuntimeError("The session closed before retrieval completed.")
            if revision != self.selection_revision:
                self.status = "idle"
                self.message = "Discarded a result for an earlier selection."
                raise RuntimeError(
                    "The selection changed before retrieval completed."
                )
            self.result = result
            self.result_revision = revision
            self.result_is_stale = False
            self.status = "succeeded"
            self.error = ""
            self.message = "ClimateData retrieval succeeded."
        return result

    def cancel(self) -> bool:
        """Invalidate the active job and request cancellation where possible."""
        with self._lock:
            job = self._active_job
            if job is None or job.future is None or job.future.done():
                return False
            job.cancelled = True
            self.status = "cancelling"
            self.message = (
                "Cancellation requested. Backend work may continue until it ends."
            )
            return job.future.cancel()

    def close(self) -> None:
        """Reject later results and request cancellation during session cleanup."""
        with self._lock:
            self._closed = True
            job = self._active_job
            if job is not None:
                job.cancelled = True
                if job.future is not None:
                    job.future.cancel()

    @staticmethod
    def normalize_result(result: Any) -> xr.Dataset | dict[str, xr.Dataset]:
        """Validate and normalize a ClimateData result."""
        if result is None:
            raise ValueError("ClimateData returned no data.")
        if isinstance(result, xr.Dataset):
            return ClimateDataSession._validate_dataset(result)
        if isinstance(result, xr.DataArray):
            return ClimateDataSession._array_to_dataset(result)
        if isinstance(result, Mapping):
            if not result:
                raise ValueError("ClimateData returned an empty result mapping.")
            normalized = {}
            for key, value in result.items():
                if not isinstance(key, str) or not key.strip():
                    raise ValueError("Result mapping keys must be non-empty strings.")
                if isinstance(value, xr.DataArray):
                    dataset = ClimateDataSession._array_to_dataset(value)
                elif isinstance(value, xr.Dataset):
                    dataset = ClimateDataSession._validate_dataset(value)
                else:
                    raise TypeError(
                        f"Unsupported result for {key!r}: {type(value).__name__}."
                    )
                normalized[key] = dataset
            return normalized
        raise TypeError(f"Unsupported ClimateData result: {type(result).__name__}.")

    @staticmethod
    def _array_to_dataset(data: xr.DataArray) -> xr.Dataset:
        """Convert a named DataArray to a Dataset without losing metadata."""
        if not isinstance(data.name, str) or not data.name.strip():
            raise ValueError("A DataArray result must have a non-empty variable name.")
        return ClimateDataSession._validate_dataset(data.to_dataset())

    @staticmethod
    def _validate_dataset(data: xr.Dataset) -> xr.Dataset:
        """Reject datasets that contain no usable data variables."""
        if not data.data_vars or data.nbytes == 0:
            raise ValueError("ClimateData returned an empty dataset.")
        return data

    def _read_selection(self) -> dict[str, Any]:
        """Read and validate the public query copy."""
        query = self._client.copy_query()
        if not isinstance(query, Mapping):
            raise TypeError("ClimateData.copy_query() must return a mapping.")
        unknown = set(query) - set(_QUERY_SETTERS)
        if unknown:
            raise ValueError(f"Unsupported query fields: {sorted(unknown)}")
        return copy.deepcopy(dict(query))

    def _replace_selection(
        self, candidate: Mapping[str, Any], previous: Mapping[str, Any]
    ) -> None:
        """Replace query state and restore the old state if a setter fails."""
        try:
            self._write_selection(candidate)
        except Exception:
            try:
                self._write_selection(previous)
            except Exception as restore_error:
                raise RuntimeError(
                    "ClimateData selection failed and the previous selection "
                    "could not be restored."
                ) from restore_error
            raise

    def _write_selection(self, query: Mapping[str, Any]) -> None:
        """Reset the persistent client and apply a complete query."""
        self._client.reset()
        for field, setter_name in _QUERY_SETTERS.items():
            if field in query:
                setter = getattr(self._client, setter_name)
                setter(copy.deepcopy(query[field]))

    def _clear_invalid_dependents(
        self, candidate: dict[str, Any], changed: set[str]
    ) -> list[str]:
        """Clear selections that no longer match their upstream options."""
        changed_option_fields = changed.intersection(_OPTION_ORDER)
        if not changed_option_fields:
            return []

        first_changed = min(
            _OPTION_ORDER.index(field) for field in changed_option_fields
        )
        cleared = []
        for index, field in enumerate(
            _OPTION_ORDER[first_changed:], start=first_changed
        ):
            if field not in candidate:
                continue
            filters = {
                key: value
                for key, value in candidate.items()
                if key in _OPTION_ORDER and _OPTION_ORDER.index(key) < index
            }
            options = self._get_options(field, filters)
            selected = candidate[field]
            values = (
                selected if isinstance(selected, (list, tuple, set)) else [selected]
            )
            if all(value in options for value in values):
                continue
            if field in changed:
                raise ValueError(
                    f"Invalid {field} selection for the current upstream options."
                )
            del candidate[field]
            cleared.append(field)
        return cleared

    def _get_options(self, field: str, query: Mapping[str, Any]) -> list[str]:
        """Load validated options from the injected or public provider."""
        if self._option_provider is not None:
            options = self._option_provider(field, copy.deepcopy(dict(query)))
        else:
            if field in {"network_id", "station_id"}:
                if query.get("catalog") not in (None, "hdp"):
                    options = []
                else:
                    from climakitae.new_core.data_access.data_access import DataCatalog

                    catalog_df = DataCatalog().hdp.df
                    network_ids = query.get("network_id")
                    if field == "station_id" and network_ids is not None:
                        values = (
                            network_ids
                            if isinstance(network_ids, (list, tuple, set))
                            else [network_ids]
                        )
                        catalog_df = catalog_df[catalog_df["network_id"].isin(values)]
                    options = sorted(catalog_df[field].dropna().unique().tolist())
            else:
                if self._option_factory is None:
                    self._option_factory = _create_dataset_factory()
                options = self._option_factory.get_catalog_options(
                    field, query=copy.deepcopy(dict(query))
                )
        if isinstance(options, (str, bytes)) or not isinstance(options, Sequence):
            raise TypeError(f"Option lookup for {field} must return a sequence.")
        return list(options)

    def _execute(self, query: Mapping[str, Any]) -> xr.Dataset | dict[str, xr.Dataset]:
        """Run one deep snapshot through a separate ClimateData instance."""
        client = self._backend_factory(verbosity=-2)
        if client is self._client:
            raise RuntimeError("A retrieval must use a separate ClimateData instance.")
        self._write_to_client(client, query)
        return self.normalize_result(client.get())

    @staticmethod
    def _write_to_client(client: Any, query: Mapping[str, Any]) -> None:
        """Apply a complete query through the public setter methods."""
        unknown = set(query) - set(_QUERY_SETTERS)
        if unknown:
            raise ValueError(f"Unsupported query fields: {sorted(unknown)}")
        for field, setter_name in _QUERY_SETTERS.items():
            if field in query:
                setter = getattr(client, setter_name)
                setter(copy.deepcopy(query[field]))

    def _worker_done(self, job: _ExecutionJob, future: Future) -> None:
        """Release worker capacity and schedule the session-state update."""
        _WORKER_SLOTS.release()
        try:
            result = future.result()
            error = ""
        except Exception as exc:
            result = None
            error = str(exc) or type(exc).__name__

        try:
            self._dispatch(lambda: self._apply_completion(job, result, error))
        except Exception as exc:
            self._apply_completion(
                job, None, f"Could not update the retrieval state: {exc}"
            )

    def _apply_completion(
        self,
        job: _ExecutionJob,
        result: xr.Dataset | dict[str, xr.Dataset] | None,
        error: str,
    ) -> None:
        """Apply a result only when its job and selection are still current."""
        with self._lock:
            if self._active_job is not job:
                return
            self._active_job = None
            if self._closed or job.cancelled:
                self.status = "cancelled"
                self.message = "Retrieval cancelled. Backend work may have continued until it ended."
                return
            if job.revision != self.selection_revision:
                self.status = "idle"
                self.message = "Discarded a result for an earlier selection."
                return
            if error:
                self.status = "failed"
                self.error = error
                self.message = "ClimateData retrieval failed."
                return
            self.result = result
            self.result_revision = job.revision
            self.result_is_stale = False
            self.status = "succeeded"
            self.error = ""
            self.message = "ClimateData retrieval succeeded."
