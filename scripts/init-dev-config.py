#!/usr/bin/env python3
"""Create private access token and a development TLS certificate without printing secrets."""

import argparse
import ipaddress
import os
from pathlib import Path
import re
import secrets
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--public-host",
        action="append",
        default=[],
        help="Browser hostname or IP to include in the certificate SAN; may be repeated.",
    )
    parser.add_argument("--config-dir", type=Path, default=Path.home() / ".config/codex-rc")
    args = parser.parse_args()
    config = args.config_dir.expanduser()
    config.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(config, 0o700)
    token = config / "access-token"
    if not token.exists():
        fd = os.open(token, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
    cert, key = config / "tls.crt", config / "tls.key"
    if cert.exists() != key.exists():
        parser.error("Incomplete existing certificate pair; refusing to overwrite.")
    if not cert.exists():
        names = ["DNS:localhost", "IP:127.0.0.1"]
        for host in args.public_host:
            try:
                names.append(f"IP:{ipaddress.ip_address(host)}")
            except ValueError:
                if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
                    parser.error("Invalid hostname")
                names.append("DNS:" + host)
        os.umask(0o077)
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-sha256",
                "-nodes",
                "-days",
                "365",
                "-subj",
                "/CN=Codex RC Development",
                "-addext",
                "subjectAltName=" + ",".join(names),
                "-addext",
                "extendedKeyUsage=serverAuth",
                "-keyout",
                str(key),
                "-out",
                str(cert),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        os.chmod(key, 0o600)
    print("Private access token:", token)
    print("Development certificate:", cert)
    subprocess.run(["openssl", "x509", "-in", str(cert), "-noout", "-fingerprint", "-sha256"], check=True)


if __name__ == "__main__":
    main()
