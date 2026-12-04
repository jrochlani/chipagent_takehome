"""Entry point:  python -m atlas run --ip rv_timer   (see atlas/run.py for options)."""
import sys

from atlas.run import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
