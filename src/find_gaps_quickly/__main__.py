"""Lets `python -m find_gaps_quickly` do the same as the typed command."""

import sys

from find_gaps_quickly.cli import main

if __name__ == "__main__":
    sys.exit(main())
