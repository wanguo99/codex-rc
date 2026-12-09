"""Publish a tagged LAN candidate with durable GitLab package links."""

import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def request(url, method="GET", payload=None, content_type=None, content_length=None):
    headers = {"JOB-TOKEN": os.environ["CI_JOB_TOKEN"]}
    if content_type:
        headers["Content-Type"] = content_type
    if content_length is not None:
        headers["Content-Length"] = str(content_length)
    opener = build_opener(NoRedirect())
    return opener.open(Request(url, data=payload, headers=headers, method=method), timeout=120)


def file_sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def upload(url, path, checksum):
    try:
        with request(url) as response:
            if hashlib.file_digest(response, "sha256").hexdigest() != checksum:
                raise ValueError(f"Existing package file has a different checksum: {path.name}")
            return
    except HTTPError as exc:
        if exc.code != 404:
            raise
    with (
        path.open("rb") as stream,
        request(url, "PUT", stream, "application/octet-stream", path.stat().st_size) as response,
    ):
        if response.status != 201:
            raise ValueError(f"Could not upload {path.name}")


def main():
    tag = os.environ["CI_COMMIT_TAG"]
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+-rc\.[0-9]+", tag):
        raise ValueError("This workflow only publishes candidate tags.")
    project = f"{os.environ['CI_API_V4_URL']}/projects/{os.environ['CI_PROJECT_ID']}"
    registry = f"{project}/packages/generic/codex-rc/{tag}"
    paths = [
        Path("release-linux/codex-rc-linux-amd64"),
        Path("release-windows/codex-rc-windows-amd64.exe"),
        Path("release-windows/codex-rc-setup-x64.exe"),
    ]
    checksums = {path: file_sha256(path) for path in paths}
    manifest = Path("SHA256SUMS")
    manifest.write_text(
        "".join(f"{digest}  {path.name}\n" for path, digest in checksums.items()), encoding="ascii"
    )
    checksums[manifest] = file_sha256(manifest)
    for path, checksum in checksums.items():
        upload(f"{registry}/{path.name}", path, checksum)
    links = [
        {"name": path.name, "url": f"{registry}/{path.name}", "link_type": "package"} for path in checksums
    ]
    release = {
        "name": f"Codex RC {tag} · LAN candidate",
        "tag_name": tag,
        "description": f"Built and checked by GitLab pipeline {os.environ['CI_PIPELINE_URL']}.",
        "assets": {"links": links},
    }
    try:
        with request(f"{project}/releases/{tag}") as response:
            existing = json.load(response)
    except HTTPError as exc:
        if exc.code != 404:
            raise
        with request(f"{project}/releases", "POST", json.dumps(release).encode(), "application/json"):
            return
    expected_urls = {link["url"] for link in links}
    if {link["url"] for link in existing["assets"]["links"]} != expected_urls:
        raise ValueError(f"Existing release {tag} has different asset links.")


if __name__ == "__main__":
    main()
