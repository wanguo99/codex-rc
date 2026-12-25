"""Read-only release discovery for portable servers without a managed installer."""

import asyncio
import json
import os
import random
from time import time

import httpx

from .. import __version__
from . import update_state


class ReleaseNotices:
    def __init__(self, directory, channel, commit):
        self.directory = directory
        self.channel = channel
        self.commit = commit
        self.next_check = self.retry_at = self.manual_after = 0
        self.latest = self.checked = self.error = self.operation = None
        self.atom_etag = None
        self.atom_tags = []
        self.checking = False
        self.wake = asyncio.Event()
        self.settings = update_state.public_settings(directory, False)
        if self.settings["revision"]:
            self.channel = self.settings["channel"]

    def reload(self):
        self.settings = update_state.public_settings(self.directory, False)
        if self.channel != self.settings["channel"]:
            self.latest = self.checked = self.error = None
        self.channel = self.settings["channel"]
        self.next_check = (self.checked or 0) + update_state.PERIODS[self.settings["period"]]
        self.wake.set()

    def available(self):
        # Even a malformed policy must never fall through to another authorization mode.
        return not self.directory.is_symlink() and not os.path.lexists(self.directory / "policy.json")

    def view(self):
        return dict(
            period=self.settings["period"],
            strategy=self.settings["strategy"],
            revision=self.settings["revision"],
            latest=self.latest,
            currentCommit=self.commit,
            channel=self.channel,
            checkedAt=self.checked,
            installable=False,
            operationId=self.operation,
            error=self.error,
            state="checking" if self.checking else "failed" if self.error else "idle",
        )

    async def fetch(self):
        versions = []
        async with httpx.AsyncClient(trust_env=False, timeout=8) as client:

            async def read(url, *, params=None, etag=None):
                headers = {"Accept-Encoding": "identity"}
                if etag:
                    headers["If-None-Match"] = etag
                async with client.stream("GET", url, params=params, headers=headers) as response:
                    if response.status_code == 304 and etag:
                        return None, etag
                    response.raise_for_status()
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(data) + len(chunk) > 4 * 1024 * 1024:
                            raise ValueError("Oversized feed")
                        data.extend(chunk)
                    return data, response.headers.get("ETag")

            web = update_state.RELEASE_WEB
            try:
                async with asyncio.timeout(4):
                    raw, etag = await read(web + ".atom", etag=self.atom_etag)
                    if raw is not None:
                        self.atom_tags = update_state.atom_versions(raw)
                        self.atom_etag = etag
                    expected = update_state.stable_link(self.atom_tags, self.channel, __version__)
                    if expected:
                        latest = await client.head(web + "/latest")
                        if latest.status_code != 302 or latest.headers.get("Location") != expected:
                            raise ValueError("Unconfirmed stable tag")
                    return self.atom_tags
            except (OSError, httpx.HTTPError, ValueError):
                pass
            for page in range(1, 6):
                data, _ = await read(update_state.RELEASE_API, params={"per_page": 30, "page": page})
                entries = json.loads(data)
                for version, preview, _ in update_state.release_rows(entries):
                    if not preview or self.channel == "preview":
                        versions.append(version)
                if len(entries) < 30:
                    break
        return versions

    async def check(self, operation=None):
        now = time()
        if not self.available() or self.checking:
            return self.view()
        if now < self.retry_at:
            if operation:
                raise BlockingIOError
            return self.view()
        if operation:
            if operation == self.operation:
                return self.view()
            if now < self.manual_after:
                raise BlockingIOError
            self.operation = operation
            self.manual_after = now + 15
        elif self.settings["period"] == "off" or now < self.next_check:
            return self.view()
        revision = self.settings["revision"]
        self.checking = True
        try:
            async with asyncio.timeout(20):
                versions = await self.fetch()
            if revision != self.settings["revision"]:
                return self.view()
            newer = [
                tag
                for tag in versions
                if (self.channel == "preview" or "-rc" not in tag)
                and update_state.release_version(tag) > update_state.release_version(__version__)
            ]
            self.latest = max(newer, key=update_state.release_version, default=None)
            self.checked = time()
            self.error = None
            self.next_check = (
                self.checked + update_state.PERIODS[self.settings["period"]] + random.randint(0, 600)
            )
        except (ValueError, OSError, httpx.HTTPError, KeyError, TypeError, RecursionError) as exc:
            if revision != self.settings["revision"]:
                return self.view()
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (403, 429):
                self.retry_at = time() + 3600
            self.next_check = max(self.retry_at, time() + 300)
            self.error = "检查失败，已保留上次结果。"
        finally:
            self.checking = False
        return self.view()

    async def maintain(self):
        while True:
            if self.available():
                await self.check()
            delay = (
                max(30, self.next_check - time())
                if self.available() and self.settings["period"] != "off"
                else 3600
            )
            try:
                await asyncio.wait_for(self.wake.wait(), delay)
                self.wake.clear()
            except TimeoutError:
                pass
