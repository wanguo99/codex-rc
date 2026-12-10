"""Build the pinned SQLite library included in the Linux portable artifact."""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import os
import tempfile
import subprocess
from urllib.request import urlopen
from zipfile import ZipFile

ARCHIVE = "sqlite-amalgamation-3540100"
SOURCE = "https://www.sqlite.org/2026/" + ARCHIVE + ".zip"
SHA3_256 = "92281c86e2957f9b9305890f9ac04204caa7b677cc868dc326d942689df28e30"


def verified_source(cache: Path | None = None):
    target = None
    if cache is not None:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        if cache.is_symlink() or not cache.is_dir():
            raise ValueError("Invalid SQLite source cache.")
        target = cache / (ARCHIVE + ".zip")
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError("SQLite source cache must not be a symlink.")
    if target is not None and target.is_file():
        with target.open("rb") as stream:
            archive = stream.read(5_000_000)
    else:
        with urlopen(SOURCE, timeout=30) as response:
            archive = response.read(5_000_000)
    if hashlib.sha3_256(archive).hexdigest() != SHA3_256:
        raise ValueError("SQLite source does not match its pinned digest.")
    if target is not None and not target.exists():
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as file:
            temporary = Path(file.name)
            try:
                file.write(archive)
                file.flush()
                os.fsync(file.fileno())
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--source-cache", type=Path, help="Reuse independently verified pinned source archives."
    )
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    archive = verified_source(args.source_cache)
    with ZipFile(BytesIO(archive)) as sources:
        file = output / "sqlite3.c"
        file.write_bytes(sources.read(ARCHIVE + "/sqlite3.c"))
    subprocess.run(
        [
            "cc",
            "-O2",
            "-fPIC",
            "-shared",
            "-Wl,-soname,libsqlite3.so.0",
            "-DSQLITE_ENABLE_COLUMN_METADATA",
            "-DSQLITE_ENABLE_FTS5",
            "-DSQLITE_ENABLE_RTREE",
            str(file),
            "-o",
            str(output / "libsqlite3.so.0"),
            "-ldl",
            "-lpthread",
            "-lm",
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
