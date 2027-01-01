"""INT-102. Replay the 023 cold H064 revocation with strict, non-exporting refusal checks."""

from contextlib import asynccontextmanager
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch
from uuid import UUID

ORIGINAL = "171566612f0afb69fd162d378406628000cabeed"
COLD = "quota_service_023_revoke.py"
# Digests of the public constants in the frozen product sources. Never collect response text.
DETAILS = {
    (401, "AUTH_REQUIRED"): "3fc58c166e2a689224a8ee0ca0e886501a72a2199c5532423bff2d10d5949a41",
    (409, "STALE_SCOPE"): "6b851274be2cefd070fff60ff8a3b5d35226520a1402a719e8b9d7db3f8bf183",
    (503, "TARGET_READ_UNAVAILABLE"): "0fe5280b958cc4dc4e03812fe54671fbaf7d83212c80d442f6c41d32e4548450",
}


def unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("duplicate")
    return dict(pairs)


def validate(reply, marker, seen):
    """Whitelist the complete decoded error. Keep the identifier in memory only."""
    if (
        type(reply.status_code) is not int
        or "x-rc-stub" in reply.headers
        or reply.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json"
    ):
        raise ValueError("unexpected refusal type")
    try:
        text = reply.content.decode("utf-8")
        data = json.loads(text, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ValueError("invalid refusal encoding") from None
    if type(data) is not dict or set(data) != {"code", "detail", "requestId"}:
        raise ValueError("unexpected refusal fields")
    if not all(type(v) is str and v and marker not in v for v in data.values()):
        raise ValueError("unexpected refusal values")
    try:
        identifier = UUID(data["requestId"])
        approved = sha256(data["detail"].encode()).hexdigest()
    except ValueError:
        raise ValueError("invalid refusal values") from None
    if identifier.version != 4 or str(identifier) != data["requestId"] or identifier in seen:
        raise ValueError("invalid or repeated identifier")
    if DETAILS.get((reply.status_code, data["code"])) != approved:
        raise ValueError("unapproved error code or description")
    seen.add(identifier)


async def strict(original_revoke, target, *args):
    import quota_service_023_probe as core

    seen = set()
    host = target.host
    original_hold = host.hold
    original_blocked = core.blocked
    marked = False

    @asynccontextmanager
    async def observed_hold(method, requests):
        nonlocal marked
        async with original_hold(method, requests) as tasks:
            assert method == core.LIMITS and len(host.held) == len(tasks) == 1
            result = json.loads(host.held[0][1])["result"]["rateLimitsByLimitId"]["codex"]
            assert result["private"] == core.PRIVATE and result["primary"]["usedPercent"] == 6.25
            marked = True
            yield tasks

    def checked(reply):
        validate(reply, core.PRIVATE, seen)
        return original_blocked(reply)

    with patch.object(host, "hold", observed_hold), patch.object(core, "blocked", checked):
        await original_revoke(target, *args)
    assert marked and len(seen) == 3
    core.record("strict", marked=True, checked=3, distinct=True, exactFields=True, publicDetail=True)


def outside():
    from argparse import ArgumentParser
    import shutil

    from batch import ROOT, git, require
    from candidate_controls import bound
    import quota_service_023 as runner

    def stage(src, pins):
        runner.stage(src, pins)
        shutil.copyfile(Path(__file__).with_name(COLD), src / COLD)
        for name in (COLD, runner.PROBE):
            require(
                (src / name).read_bytes() == git(ROOT, "show", ORIGINAL + ":integration/" + name),
                "Changed primary probe",
            )
        shutil.copyfile(Path(__file__), src / Path(__file__).name)

    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    invoke = bound(runner.run, stage=stage, PROBE=Path(__file__).name, __file__=__file__)
    return invoke(args.matrix.resolve(strict=True), args.output.absolute())


if __name__ == "__main__":
    if Path.cwd() != Path("/lab"):
        raise SystemExit(outside())
    if not __debug__ or sys.argv[1:] not in (["B"], ["D"]):
        raise SystemExit("Isolated probe required")
    import quota_service_023_revoke as original

    # Capture the unchanged callback before installing the wrapper in this private process.
    inspect = partial(strict, original.revoke)
    try:
        with patch.object(original, "revoke", inspect):
            original.inside(sys.argv[1])
    except Exception:
        raise SystemExit("INT-102 private control failed") from None
