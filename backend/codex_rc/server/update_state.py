"""Private, single-slot mailbox between the Web process and the independent updater."""

import json
import os
import re
import tempfile
from contextlib import contextmanager
from time import time
from xml.etree import ElementTree

RELEASE_WEB = "https://github.com/wanguo99/codex-rc/releases"
RELEASE_API = "https://api.github.com/repos/wanguo99/codex-rc/releases"
RELEASE_VERSION = re.compile(
    r"(0|[1-9]\d{0,6})\.(0|[1-9]\d{0,6})\.(0|[1-9]\d{0,6})(?:-rc(\.[0-9]{1,6})?)?", re.ASCII
)


def release_version(tag):
    match = RELEASE_VERSION.fullmatch(tag)
    if not match:
        raise ValueError("Invalid release version")
    major, minor, patch, rc = match.groups()
    return (int(major), int(minor), int(patch), "-rc" not in tag, int(rc[1:] if rc else 0))


def atom_versions(raw):
    # Only accept tag links from this repository. Never follow a feed-supplied URL.
    if not isinstance(raw, (bytes, bytearray)) or b"<!DOCTYPE" in raw or b"\0" in raw:
        raise ValueError("Invalid release feed")
    ns = "{http://www.w3.org/2005/Atom}"
    try:
        root = ElementTree.fromstring(raw.decode("utf-8"))
    except ElementTree.ParseError as exc:
        raise ValueError("Invalid release feed") from exc
    prefix = RELEASE_WEB + "/tag/v"
    tags = set()
    if root.tag == ns + "feed":
        for link in root.findall(f"{ns}entry/{ns}link"):
            href = link.get("href", "")
            if link.get("rel") == "alternate" and href.startswith(prefix):
                tag = href[len(prefix) :]
                if RELEASE_VERSION.fullmatch(tag):
                    tags.add(tag)
    if not tags:
        raise ValueError("Missing release tags")
    return sorted(tags, key=release_version, reverse=True)


def stable_link(tags, channel, current):
    # Atom omits GitHub's prerelease flag. Confirm a new plain tag via /latest.
    if channel == "stable":
        stable = next((tag for tag in tags if "-rc" not in tag), None)
        if stable is None:
            raise ValueError("Stable version outside recent feed")
        if release_version(stable) > release_version(current):
            return RELEASE_WEB + "/tag/v" + stable
    return None


def release_rows(data, assets=None):
    if not isinstance(data, list):
        raise ValueError("Invalid GitHub response")
    for row in data:
        tag = row["tag_name"]
        if (
            row["draft"]
            or not isinstance(tag, str)
            or not tag.startswith("v")
            or not RELEASE_VERSION.fullmatch(tag[1:])
        ):
            continue
        yield [
            tag[1:],
            row["prerelease"] or "-rc" in tag,
            bool(assets and assets.issubset({a["name"] for a in row["assets"]})),
        ]


ACTIVE = {"queued", "checking", "downloading", "verifying", "switching"}


def read(directory, name):
    path = directory / name
    if not path.is_file() or path.is_symlink():
        return {}
    return json.loads(path.read_bytes())


def policy(directory):
    try:
        for path in (directory, directory / "policy.json"):
            if path.is_symlink() or path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o077:
                return {}
        value = read(directory, "policy.json")
        if isinstance(value.get("admins"), list) and value.get("channel") in ("stable", "preview"):
            return value
    except (OSError, ValueError, AttributeError):
        pass
    return {}


def write(directory, name, data):
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as tmp:
        tmp.write(json.dumps(data).encode())
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, directory / name)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def locked(directory):
    import fcntl

    with (directory / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def view(directory):
    cache = read(directory, "cache.json")
    job = read(directory, "job.json")
    settings = public_settings(directory, True)
    if cache.get("channel", settings["channel"]) != settings["channel"] or (
        cache.get("source") == "local" and not policy(directory).get("localPublisher")
    ):
        cache = {}
    settings["source"] = cache.get("source", "github")
    installable = bool(cache.get("installable"))
    phase = None
    if job.get("action") == "install":
        if job.get("state") == "switching":
            phase = "restarting" if job.get("restarting") else "installing"
        elif job.get("state") in ("queued", "downloading", "verifying"):
            phase = job["state"]
    return dict(
        localAvailable=bool(policy(directory).get("localPublisher")),
        localCommit=cache.get("localCommit") if settings["source"] == "local" else None,
        installPhase=phase,
        downloadedBytes=job.get("downloadedBytes") if phase == "downloading" else None,
        totalBytes=job.get("totalBytes") if phase == "downloading" else None,
        **settings,
        managed=True,
        configurable=policy(directory).get("policyVersion") == 2,
        latest=cache.get("latest"),
        checkedAt=cache.get("checkedAt"),
        installable=installable,
        requiresRefresh=installable and bool(cache.get("requiresRefresh")),
        state=job.get("state", "idle"),
        operationId=job.get("id"),
        error=job.get("error") or cache.get("error"),
        currentCommit=cache.get("currentCommit"),
    )


def enqueue(directory, identity, action, target, operation):
    from dataclasses import asdict

    with locked(directory):
        job = read(directory, "job.json")
        if job.get("id") == operation:
            if job.get("identity", {}).get("user_id") != identity.user_id or (action, target) != (
                job["action"],
                job["target"],
            ):
                raise ValueError
            return view(directory), False
        if job.get("state") in ACTIVE or (
            action == job.get("action") == "install" and time() - job.get("submitted", 0) < 15
        ):
            raise BlockingIOError
        status = view(directory)
        if action == "install":
            expected = status["localCommit"] if status["source"] == "local" else status["latest"]
            if not target or not status["installable"] or expected != target:
                raise ValueError
        elif target is not None:
            raise ValueError
        write(
            directory,
            "job.json",
            dict(
                id=operation,
                action=action,
                target=target,
                identity=asdict(identity),
                submitted=time(),
                state="queued",
            ),
        )
        return view(directory), True


PERIODS = {"daily": 86400, "weekly": 604800, "monthly": 2592000, "off": 0}


def preferences(directory, managed):
    config = policy(directory) if managed else {}
    defaults = dict(period="daily", strategy="notify", channel=config.get("channel", "stable"), revision=None)
    if managed and config.get("policyVersion") != 2:
        return defaults
    if directory.is_symlink():
        return dict(defaults, period="off")
    try:
        saved = read(directory, "managed-settings.json" if managed else "notice-settings.json")
    except (ValueError, OSError):
        return dict(defaults, period="off")
    if not isinstance(saved, dict):
        return dict(defaults, period="off")
    if not saved:
        return defaults
    if (
        saved.get("source", "github") not in ("local", "github")
        or not isinstance(saved.get("period"), str)
        or saved.get("period") not in PERIODS
        or not isinstance(saved.get("revision"), str)
        or saved.get("strategy") not in ("notify", "ignore", "auto")
        or saved.get("channel") not in ("stable", "preview")
    ):
        return dict(defaults, period="off")
    return saved


def save_preferences(directory, managed, actor, settings, operation):
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or directory.stat().st_uid != os.geteuid() or directory.stat().st_mode & 0o077:
        raise ValueError("Unsafe updates directory")
    with locked(directory):
        policy_now = policy(directory)
        if managed and (policy_now.get("policyVersion") != 2 or actor.user_id not in policy_now["admins"]):
            raise ValueError("Worker changed")
        if not managed and os.path.lexists(directory / "policy.json"):
            raise ValueError("Installation changed")
        old = preferences(directory, managed)
        if old["revision"] == operation:
            return
        if settings["revision"] != old["revision"] or (
            managed and read(directory, "job.json").get("state") in ACTIVE
        ):
            raise BlockingIOError
        if settings["strategy"] == "auto" and (
            not managed or not settings["confirmAutomatic"] or settings["period"] == "off"
        ):
            raise ValueError("Automatic installation requires explicit consent")
        write(
            directory,
            "managed-settings.json" if managed else "notice-settings.json",
            dict(
                period=settings["period"],
                strategy=settings["strategy"],
                channel=settings["channel"],
                revision=operation,
                owner=actor.user_id,
            ),
        )


def public_settings(directory, managed):
    prefs = preferences(directory, managed)
    return dict(
        source=prefs.get("source", "github"),
        **{k: prefs[k] for k in ("period", "strategy", "channel", "revision")},
    )
