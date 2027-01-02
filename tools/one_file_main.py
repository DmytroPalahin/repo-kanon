"""The audit of repo-kanon in one file: `python3 repo-kanon.pyz --help` says how to use it.

tools/one_file.py packs this as the __main__.py of the archive, which Python starts.
"""

from importlib import import_module
from pathlib import Path
import sys

NEEDED = (3, 9)


def main() -> int:
    """Run the audit, or say which Python it needs."""
    if sys.version_info < NEEDED:
        # before the audit is read: an older Python cannot, and would say so in its own words
        sys.stderr.write(
            f"error: repo-kanon needs Python {NEEDED[0]}.{NEEDED[1]} or newer, "
            f"and this is {sys.version_info[0]}.{sys.version_info[1]}\n"
        )
        return 2
    # the scripts of the archive go first: another module named audit is not this one
    sys.path.insert(0, str(Path(__file__).parent / "scripts"))
    code: int = import_module("audit").main()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
