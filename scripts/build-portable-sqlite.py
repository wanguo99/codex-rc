"""Build the pinned SQLite library included in the Linux portable artifact."""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import subprocess
from urllib.request import urlopen
from zipfile import ZipFile

ARCHIVE = "sqlite-amalgamation-3540100"
SOURCE = "https://www.sqlite.org/2026/" + ARCHIVE + ".zip"
SHA3_256 = "92281c86e2957f9b9305890f9ac04204caa7b677cc868dc326d942689df28e30"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with urlopen(SOURCE, timeout=30) as response:
        archive = response.read(5_000_000)
    if hashlib.sha3_256(archive).hexdigest() != SHA3_256:
        raise ValueError("Downloaded SQLite source does not match its pinned digest.")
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
