# Keep migration implementation in climakitaegui

The migration must use a released `climakitae` backend without changing the upstream repository.
GUI integration must use public backend interfaces rather than private state or parsed display output.
If a required public interface is unavailable, the GUI release remains blocked.

Independent legacy analysis and plotting helpers may remain.
Neither direct nor indirect `DataParameters` use or legacy retrieval may remain in supported workflows.
This boundary avoids expanding the work into complete removal of legacy `climakitae` modules.
