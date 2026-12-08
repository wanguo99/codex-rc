"""Operating-system services used by the RC host."""

import sys

if sys.platform == "win32":
    from . import windows as host
else:
    from . import linux as host

__all__ = ["host"]
