"""Operating-system services used by the RC host."""

import os
from pathlib import Path
import sys
from uuid import uuid4

if sys.platform == "win32":
    from . import windows as host
else:
    from . import linux as host


def write_new_private_file(path: Path, value: bytes) -> None:
    """Publish a complete private file at an unoccupied name on the same volume."""
    stage = path.with_name(f".private-write-{uuid4().hex}")
    try:
        with host.create_private_exclusive(stage) as stream:
            stream.write(value)
            stream.flush()
            os.fsync(stream.fileno())
        host.publish_new_private_file(stage, path)
    finally:
        stage.unlink(missing_ok=True)


__all__ = ["host", "write_new_private_file"]
