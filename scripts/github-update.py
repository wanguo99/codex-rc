#!/usr/bin/env python3
"""One timer tick. Runs outside RC as its unprivileged owner, never as root."""

import argparse
import json
import os
import random
import runpy
import signal
import sqlite3
import subprocess
import tempfile
import time
import tomllib
import uuid
from contextlib import closing
from functools import lru_cache
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
P = runpy.run_path(str(HERE / "publish-central.py"))
B = runpy.run_path(str(HERE / "binary-release.py"))
SUPPORT = HERE if (HERE / "update_state.py").is_file() else HERE.parent / "backend/codex_rc/server"
S = runpy.run_path(str(SUPPORT / "update_state.py"))
W = runpy.run_path(str(SUPPORT / "web_identity.py"))
API = S["RELEASE_API"]
WEB = S["RELEASE_WEB"]
ATOM = WEB + ".atom"
ASSETS = {B["ARCHIVE"], B["SIGNATURE"], B["MANIFEST"]}
require = P["require"]


def asset_host(url):
    u = urlsplit(url)
    return u.scheme == "https" and u.netloc in (
        "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
    )


class Redirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req is not None and req.get_method() == "HEAD":
            return None
        require(asset_host(newurl), "Unexpected download redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def redirect_location(url):
    # Inspect the public link without transferring the HTML or archive.
    try:
        with build_opener(ProxyHandler({}), Redirect()).open(Request(url, method="HEAD"), timeout=3):
            raise ValueError("Expected release redirect")
    except HTTPError as exc:
        with exc:
            if exc.code != 302:
                raise
            return exc.headers.get("Location", "")


def fetch(url, limit, destination=None, etag=None, *, progress=None):
    headers = {"User-Agent": "codex-rc-update"}
    if destination is not None:
        headers["Accept"] = "application/octet-stream"
    if etag:
        headers["If-None-Match"] = etag
    opener = build_opener(ProxyHandler({}), Redirect())
    try:
        timeout = 3 if url == ATOM else 6 if url.startswith(WEB) else 15
        response = opener.open(Request(url, headers=headers), timeout=timeout)
    except HTTPError as exc:
        if exc.code == 304 and etag:
            exc.close()
            return None, etag
        raise
    with response:
        require(response.status == 200, "Unexpected response")
        if destination is None:
            raw = response.read(limit + 1)
            require(len(raw) <= limit, "Oversized release response")
            return (raw if url == ATOM else json.loads(raw)), response.headers.get("ETag")
        expected = response.headers.get("Content-Length")
        with destination.open("xb") as f:
            while chunk := response.read(256 * 1024):
                limit -= len(chunk)
                require(limit >= 0, "Oversized download")
                f.write(chunk)
                if progress:
                    progress(f.tell())
            if expected and f.tell() != int(expected):
                raise HTTPException("Incomplete download")


def api_releases(cache):
    items = []
    pages = []
    previous = [p for p in cache.get("pages", []) if "atom" not in p]
    for i in range(1, 6):
        old = previous[i - 1] if len(previous) >= i else {}
        data, etag = fetch(f"{API}?per_page=30&page={i}", 4 * 1024 * 1024, etag=old.get("etag"))
        if data is None:
            page = old
        else:
            rows = list(S["release_rows"](data, ASSETS))
            page = dict(etag=etag, items=rows, more=len(data) == 30)
        pages.append(page)
        items.extend(page["items"])
        if not page["more"]:
            break
    return items, pages


def releases(cache, channel, current):
    previous = next((p for p in cache.get("pages", []) if "atom" in p), {})
    try:
        raw, etag = fetch(ATOM, 4 * 1024 * 1024, etag=previous.get("etag"))
        tags = previous["atom"] if raw is None else S["atom_versions"](raw)
        expected = S["stable_link"](tags, channel, current["version"])
        if expected and redirect_location(WEB + "/latest") != expected:
            raise ValueError("Unconfirmed stable tag")
        rows = [
            (tag, "-rc" in tag, None)
            for tag in tags
            if channel == "preview" or expected == WEB + "/tag/v" + tag
        ]
        return rows, [dict(atom=tags, etag=etag)]
    except (OSError, HTTPException, ValueError, KeyError):
        return api_releases(cache)


class IncompleteRelease(RuntimeError):
    pass


@lru_cache(maxsize=10)
def asset_ids(tag):
    # One worker process handles one tick. Never trust a URL from release metadata.
    data, _ = fetch(f"{API}/tags/v{tag}", 4 * 1024 * 1024)
    require(data["tag_name"] == f"v{tag}" and data["draft"] is False, "Unexpected release")
    ids = {}
    for asset in data["assets"]:
        name = asset["name"]
        if name in ASSETS:
            value = asset["id"]
            require(type(value) is int and value > 0 and name not in ids, "Invalid asset ID")
            ids[name] = value
    if ids.keys() != ASSETS:
        raise IncompleteRelease("Incomplete release")
    return ids


def download(tag, name, directory, *, progress=None):
    require(name in ASSETS and B["VERSION"].fullmatch(tag), "Invalid asset")
    limit = B["LIMIT"] if name == B["ARCHIVE"] else 16384
    path = directory / name
    part = directory / (name + ".part")
    try:
        fetch(f"{WEB}/download/v{tag}/{name}", limit, part, progress=progress)
    except (OSError, HTTPException) as exc:
        if getattr(exc, "filename", None) and not isinstance(exc, HTTPError):
            raise
        part.unlink(missing_ok=True)
        fetch(f"{API}/assets/{asset_ids(tag)[name]}", limit, path, progress=progress)
    else:
        os.link(part, path)
        part.unlink()


def discover(cache, channel, current, key, work):
    items, pages = releases(cache, channel, current)
    candidates = sorted(
        (
            row
            for row in items
            if (channel == "preview" or not row[1])
            and B["version"](row[0]) > B["version"](current["version"])
        ),
        key=lambda row: B["version"](row[0]),
        reverse=True,
    )
    result = dict(
        pages=pages,
        checkedAt=time.time(),
        latest=None,
        installable=False,
        currentCommit=current["commit"],
        channel=channel,
        nextCheck=time.time() + 86400 + random.randint(0, 600),
    )
    for tag, _, assets in candidates[:10]:
        if not result["latest"]:
            result["latest"] = tag
        if assets is False or not key.exists():
            continue
        folder = work / tag
        folder.mkdir()
        try:
            for name in (B["MANIFEST"], B["SIGNATURE"]):
                download(tag, name, folder)
        except IncompleteRelease:
            continue
        data = B["verify_manifest"](folder, key)
        mode = B["upgrade_mode"](data, current)
        if data["version"] == tag and mode:
            if assets is None:
                try:
                    location = redirect_location(f"{WEB}/download/v{tag}/{B['ARCHIVE']}")
                    require(asset_host(location), "Unexpected archive redirect")
                except (OSError, HTTPException, ValueError):
                    try:
                        asset_ids(tag)
                    except IncompleteRelease:
                        continue
            result.update(
                latest=tag,
                installable=True,
                requiresRefresh=mode == "refresh",
                manifestHash=B["digest"](folder / B["MANIFEST"]),
            )
            break
    return result


def copy_local(source, work, name, limit, progress=None):
    fd = os.open(source, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        B["copy_input"](fd, name, work / name, limit, progress=progress)
    finally:
        os.close(fd)


def discover_local(source, channel, current, key, work):
    folder = work / "discovery"
    folder.mkdir()
    for name in (B["MANIFEST"], B["SIGNATURE"]):
        copy_local(source, folder, name, 16384)
    data = B["verify_manifest"](folder, key)
    tag = data["version"]
    result = dict(
        checkedAt=time.time(),
        currentCommit=current["commit"],
        channel=channel,
        installable=False,
        latest=None,
    )
    if data["commit"] == current["commit"] or (channel == "stable" and "-rc" in tag):
        return result
    mode = B["upgrade_mode"](data, current)
    require(mode, "Incompatible local release")
    return dict(
        result,
        latest=tag,
        localCommit=data["commit"],
        installable=True,
        requiresRefresh=mode == "refresh",
        manifestHash=B["digest"](folder / B["MANIFEST"]),
    )


def github_retry_at(exc):
    if not isinstance(exc, HTTPError) or exc.code not in (403, 429):
        return 0
    now = time.time()
    headers = exc.headers or {}
    after = headers.get("Retry-After", "")
    reset = headers.get("X-RateLimit-Reset", "")
    if after.isdecimal():
        return now + int(after)
    if reset.isdecimal() and int(reset) > now:
        return int(reset)
    return now + 3600


def discover_all(root, publisher, cache, channel, current, work):
    """Compare verified offers. GitHub wins equal versions; never combine their credentials."""
    offers = []
    pages = cache.get("pages", [])
    retry = cache.get("retryAt", 0)
    try:
        require(time.time() >= retry, "Waiting for GitHub retry")
        github = discover(cache, channel, current, root / "config/github-public.pem", work)
        pages = github.get("pages", [])
        offers.append(dict(github, source="github"))
    except (
        OSError,
        HTTPException,
        ValueError,
        RuntimeError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        if not publisher:
            raise
        retry = max(retry, github_retry_at(exc))
        failure = exc
    if publisher:
        try:
            inbox, key = P["artifact_binding"](root, publisher)
            local = discover_local(inbox, channel, current, key, work)
            offers.append(dict(local, source="local"))
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError):
            if not offers:
                raise failure
    best = max(
        offers,
        key=lambda item: (
            item["installable"],
            B["version"](item["latest"]) if item["latest"] else (),
        ),
    )
    if publisher and len(offers) == 1 and not best["latest"]:
        best["error"] = (
            "仅检查了本地源，GitHub 暂不可用。"
            if best["source"] == "local"
            else "仅检查了 GitHub，本地源暂不可用。"
        )
    return dict(best, pages=pages, retryAt=retry)


def authorize(directory, job, channel):
    actor = W["WebIdentity"](**job["identity"])
    policy = S["policy"](directory)
    require(
        actor.user_id in policy.get("admins", [])
        and S["preferences"](directory, True)["channel"] == channel
        and actor.platform_role == "admin",
        "Update permission changed",
    )
    with closing(
        sqlite3.connect((directory.parent / "central.sqlite3").as_uri() + "?mode=ro", uri=True)
    ) as db:
        require(
            W["authorized_session"](db, actor, admin=True),
            "Session changed",
        )
    return actor


def check_delegation(directory, saved):
    policy = S["policy"](directory)
    require(
        policy.get("policyVersion") == 2
        and saved["strategy"] == "auto"
        and saved["period"] != "off"
        and saved.get("owner") in policy["admins"]
        and saved.get("revision")
        and saved == S["preferences"](directory, True),
        "Update delegation changed",
    )
    with closing(
        sqlite3.connect((directory.parent / "central.sqlite3").as_uri() + "?mode=ro", uri=True)
    ) as db:
        require(
            db.execute(
                "SELECT 1 FROM users WHERE id=? AND enabled=1 AND must_change_password=0 AND platform_role='admin'",
                (saved["owner"],),
            ).fetchone(),
            "Administrator revoked",
        )


def tick(root):
    directory = root / "state/central/updates"
    policy = S["policy"](directory)
    if not policy or not policy["admins"]:
        return
    job = S["read"](directory, "job.json")
    cache = S["read"](directory, "cache.json")
    prefs = S["preferences"](directory, True)
    channel = prefs["channel"]
    publisher = policy.get("localPublisher")
    source = cache.get("source", "github")
    period = S["PERIODS"][prefs["period"]]
    key = root / "config/github-public.pem"

    def mark(phase, error=None):
        if phase == "restarting":
            phase = "switching"
            job["restarting"] = True
        job.update(state=phase, error=error)
        S["write"](directory, "job.json", job)

    queued = job.get("state") == "queued"
    if not queued and job.get("state") in S["ACTIVE"]:
        mark("interrupted", "升级进程中断，请核对服务版本和发布记录。")
        return
    if not queued:
        if not period or (not publisher and cache.get("retryAt", 0) > time.time()):
            return
        if cache.get("channel") == channel:
            due = (
                cache.get("nextCheck", 0)
                if cache.get("period") == prefs["period"] or cache.get("error")
                else cache.get("checkedAt", 0) + period
            )
            if due > time.time():
                return
    installing = queued and job["action"] == "install"
    try:
        if queued:
            actor = authorize(directory, job, channel)
            caller = "web-" + actor.user_id
        current = P["package_info"](root / "codex-rc")
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            work = Path(tmp)
            if not installing:
                if queued:
                    mark("checking")
                fresh = discover_all(root, publisher, cache, channel, current, work)
                source = fresh["source"]
                fresh.update(period=prefs["period"], nextCheck=time.time() + period + random.randint(0, 600))
                S["write"](directory, "cache.json", fresh)
                if queued:
                    mark("completed")
                elif job.get("action") == "check" and job.get("state") == "failed":
                    mark("completed")
                if (
                    queued
                    or prefs["strategy"] != "auto"
                    or not fresh["installable"]
                    or fresh.get("requiresRefresh")
                ):
                    return
                # A pre-existing automatic policy only delegated its original publisher.
                if prefs.get("source", source) != source:
                    return
                # Persist the attempt before downloading. Never replay an interrupted switch.
                attempt = dict(revision=prefs["revision"], manifest=fresh["manifestHash"])
                if S["read"](directory, "automatic-attempt.json") == attempt:
                    return
                installing = True
                job = dict(
                    id=str(uuid.uuid4()),
                    action="install",
                    target=fresh["localCommit"] if source == "local" else fresh["latest"],
                    automatic=True,
                    submitted=time.time(),
                )
                S["write"](directory, "automatic-attempt.json", attempt)
                mark("downloading")
                check_delegation(directory, prefs)
                caller = "automatic-" + prefs["owner"]
                cache = fresh
            local = source == "local"
            if local:
                inbox, key = P["artifact_binding"](root, policy["localPublisher"])
                trusted = B["read_public_key"](key)
            tag = cache["latest"]
            require(
                cache.get("installable")
                and job["target"] == (cache["localCommit"] if local else tag)
                and channel == cache["channel"]
                and cache["currentCommit"] == current["commit"]
                and 0 <= time.time() - cache["checkedAt"] < 86400
                and (
                    B["version"](tag) > B["version"](current["version"])
                    or (local and tag == current["version"])
                ),
                "Stale release",
            )
            mark("downloading")
            for name in (B["MANIFEST"], B["SIGNATURE"]):
                if local:
                    copy_local(inbox, work, name, 16384)
                else:
                    download(tag, name, work)
            require(B["digest"](work / B["MANIFEST"]) == cache["manifestHash"], "Release changed")
            data = B["verify_manifest"](work, key)
            mode = B["upgrade_mode"](data, current)
            allow_refresh = queued and cache.get("requiresRefresh") is True
            require(
                data["version"] == tag
                and (not local or data["commit"] == job["target"])
                and (mode == "exact" or (allow_refresh and mode == "refresh")),
                "Incompatible release",
            )
            size = data["size"]
            job.update(totalBytes=size, downloadedBytes=0)
            mark("downloading")
            last_write = None

            def progress(count):
                nonlocal last_write
                require(count <= size, "Archive exceeds signed size")
                now = time.monotonic()
                if last_write is None or count == size or now - last_write >= 1:
                    last_write = now
                    job["downloadedBytes"] = count
                    S["write"](directory, "job.json", job)

            if local:
                copy_local(inbox, work, B["ARCHIVE"], size, progress)
            else:
                download(tag, B["ARCHIVE"], work, progress=progress)
            mark("verifying")
            private = work / "private"
            private.mkdir()
            binary, commit = B["prepare"](
                work, private, key, current, P["package_info"], tag, allow_refresh=allow_refresh
            )

            def gate():
                if queued:
                    authorize(directory, job, channel)
                else:
                    check_delegation(directory, prefs)
                require(S["preferences"](directory, True) == prefs, "Update source changed")
                if local:
                    require(
                        commit == job["target"]
                        and policy == S["policy"](directory)
                        and P["artifact_binding"](root, policy["localPublisher"]) == (inbox, key)
                        and B["read_public_key"](key) == trusted,
                        "Local publisher changed",
                    )

            with P["release_lock"](root):
                P["assert_no_transaction"](root)
                config = root / "config/central.toml"
                profile = tomllib.loads(config.read_text())
                require(
                    Path(profile["config_dir"]).expanduser().resolve() == directory.parent, "Unmanaged state"
                )
                frpc = P["prop"](P["FRPC"], "MainPID")
                require(
                    frpc.isdecimal() and int(frpc) > 0 and P["prop"](P["FRPC"], "ActiveState") == "active",
                    "FRPC unavailable",
                )
                pid = P["runtime_pid"](root, root / "codex-rc")
                require(current == P["package_info"](root / "codex-rc"), "Service changed")
                mark("switching")
                P["record_publish"](root, caller, commit, source, "started")
                try:
                    P["publish_binary"](
                        root,
                        binary,
                        commit,
                        frpc,
                        P["file_hash"](config),
                        pid,
                        gate=gate,
                        notify=mark,
                    )
                except Exception:
                    P["record_publish"](root, caller, commit, source, "failed")
                    raise
                P["record_publish"](root, caller, commit, source, "published")
            S["write"](
                directory,
                "cache.json",
                dict(source=source, currentCommit=commit, channel=channel, nextCheck=time.time() + 60),
            )
            mark("completed")
    except Exception as exc:
        if not installing:
            retry_at = max(cache.get("retryAt", 0), github_retry_at(exc))
            cache.update(
                source=source,
                nextCheck=max(time.time() + 300, retry_at),
                channel=channel,
                installable=False,
                retryAt=retry_at,
                error="检查失败，已保留上次结果。",
            )
            S["write"](directory, "cache.json", cache)
        if (queued or installing) and job.get("state") != "rolledBack":
            mark(
                "failed",
                "升级失败，请检查授权、签名、在途操作及发布记录。"
                if installing
                else "检查失败，请稍后重试。",
            )
        print("Update failed:", type(exc).__name__, flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":

    def interrupted(_signum, _frame):
        raise InterruptedError("Update interrupted")

    signal.signal(signal.SIGTERM, interrupted)
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    root = parser.parse_args().root.resolve(strict=True)
    require(
        os.geteuid() != 0 and root.stat().st_uid == os.geteuid() and not root.stat().st_mode & 0o077,
        "Unsafe owner",
    )
    os.umask(0o077)
    directory = root / "state/central/updates"
    if S["policy"](directory):
        with S["locked"](directory):
            tick(root)
