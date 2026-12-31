"""Allow running `python -m vyom_voice` directly even when Scripts/ is not on PATH."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
