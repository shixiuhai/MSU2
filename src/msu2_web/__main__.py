"""Allow running the console with ``python -m msu2_web``."""

import sys

from msu2_web.server import main

if __name__ == "__main__":
    sys.exit(main())
