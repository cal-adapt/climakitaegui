Climakitaegui
=============
A python toolkit for adding graphical user interface and visualization tools to the [Climakitae python package](https://github.com/cal-adapt/climakitae). It does not work standalone - climakitae needs to be installed as well.

**Note:** This package is in active development and should be considered a work in progress. 

Documentation
-------------
Check out the official documentation on ReadTheDocs: https://climakitaegui.readthedocs.io/en/latest/ 

Installation
------------

Use Python 3.12 or 3.13. Install the published package with uv:

```
uv add climakitaegui
```

You can also install it with pip:

```
pip install climakitaegui
```

For local development, run these commands from the repository root:

```
uv sync --locked
uv sync --locked --extra docs
uv run --locked python -m pytest test --no-header -vv
```

The package requires `climakitae==1.6.0`. Package installation resolves this dependency
from its published metadata. It does not require the repository's `uv.lock` file.

Basic Usage
-----------

```
import climakitae as ck                           # Import the base climakitae package
import climakitaegui as ckg                       # Import the climakitaegui package
selections = ckg.Select()                         # Initialize selections object
selections.show()                                 # Pull up selections GUI to make data settings
data = selections.retrieve()                      # Retrieve the data from the AWS catalog
data = ck.load(data)                              # Read the data into memory
ckg.view(data)                                    # Generate a basic visualization of the data
```

Selection notes
---------------
Area clipping uses the backend's `all_touched=True` setting. Grid cells touched
by the selected area can be included even when their centers are outside it.

Station-adjusted WRF data uses HDP observations, not the HadISD observations
used by the legacy selector. The backend drops leap days by default.

Links
-----
* PyPI releases: https://pypi.org/project/climakitaegui/
* Source code: https://github.com/cal-adapt/climakitaegui
* Issue tracker: https://github.com/cal-adapt/climakitaegui/issues

Contributors
------------
[![Contributors](https://contrib.rocks/image?repo=cal-adapt/climakitaegui)](https://github.com/cal-adapt/climakitaegui/graphs/contributors)
