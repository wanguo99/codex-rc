"""Check the paired public service worker in a fresh HTTPS browser profile.

Use the runtime_pair.py invocation with this script. No external services or targets.
"""

import argparse
import asyncio
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from runtime_pair import probe, python_pair, rust_pair


async def worker_probe(mode, port, cert, password, script):
    # Chrome validates worker scripts independently of the page's certificate
    # setting. Trust only the temporary fixture public key in this one process.
    key = x509.load_pem_x509_certificate(cert.read_bytes()).public_key()
    info = key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    pin = b64encode(sha256(info).digest()).decode("ascii")
    with patch.dict(os.environ, {"FE_WORKER_FIXTURE_PIN": pin}):
        await probe(mode, port, cert, password, script)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rust-binary", type=Path)
    options = parser.parse_args()
    script = "worker_pair.mjs"
    with (
        patch("runtime_pair.probe", worker_probe),
        tempfile.TemporaryDirectory(prefix="fe-worker-") as directory,
    ):
        home = Path(directory)
        if options.rust_binary:
            asyncio.run(rust_pair(home, options.rust_binary.resolve(strict=True), script))
        else:
            asyncio.run(python_pair(home, script))


if __name__ == "__main__":
    main()
