"""Backward-compatible launcher shim — main app lives in `Muse.py`."""

from Muse import *  # noqa: F401, F403
from Muse import main

if __name__ == "__main__":
    main()
