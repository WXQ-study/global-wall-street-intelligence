"""Allow running as ``python -m wsi``."""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
