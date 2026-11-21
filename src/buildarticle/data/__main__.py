"""``python -m buildarticle.data <subcommand>`` entry point."""

import sys

from buildarticle.data.cli import main

if __name__ == "__main__":
    sys.exit(main())
