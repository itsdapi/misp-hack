"""Compatibility entry point for existing Windows commands and imports."""
import sys

if __name__ == "__main__":
    from uboot import main
    raise SystemExit(main())

from tools.hardware import core
sys.modules[__name__] = core
