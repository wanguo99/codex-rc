"""The platform-neutral entry point used by the complete native bundle."""

import sys

from codex_rc.portable import main


if __name__ == "__main__":
    sys.exit(main())
