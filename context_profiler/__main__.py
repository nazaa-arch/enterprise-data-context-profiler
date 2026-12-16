"""Module entrypoint for `python -m context_profiler`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
