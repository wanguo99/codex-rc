"""Operating-system services used by the RC host."""

from contextlib import contextmanager
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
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


@contextmanager
def temporary_state_directory(prefix: str):
    # A Windows service token can inherit TEMP from the account that launched
    # it. Use that token's own Local AppData for private verification state.
    parent = host.default_state_directory().parents[1] if sys.platform == "win32" else None
    with TemporaryDirectory(prefix=prefix, dir=parent) as temporary:
        state = Path(temporary) / "state"
        host.ensure_private_directory(state)
        yield state


__all__ = ["host", "temporary_state_directory", "write_new_private_file"]
