# Keep per-activity selection state separate from execution

Each GUI session keeps one persistent `ClimateData` instance for every selected activity.
This supports combined WRF and LOCA2 selections, which require separate backend queries and results.
Workers execute deep snapshots through separate instances because `get()` resets its execution instance.
A small GUI layer owns widget notifications and display settings, rather than duplicating authoritative query values.

Executing the persistent instance directly would require locked controls and state restoration after each execution.
Separate instances preserve the selection and let the GUI reject outdated results.
