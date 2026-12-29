"""Entry point: ``python cost_optimizer.py`` starts the menu-driven CLI."""

import sys

if sys.version_info < (3, 10):
    sys.exit("Cloud Cost Optimizer requires Python 3.10 or newer.")

from cloud_optimizer.cli import main  # noqa: E402  (version check must run first)

if __name__ == "__main__":
    sys.exit(main())
