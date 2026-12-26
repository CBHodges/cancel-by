"""Module entry point: `python -m cancelby_notifier run ...`."""

import sys

from .cli import main

sys.exit(main())
