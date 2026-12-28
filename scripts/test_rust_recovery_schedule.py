"""F07-027/029/030. Exercise a full minute of real recovery deadlines on synthetic targets."""

import asyncio
import secrets

from rust_diff import check
from rust_fixture import login, success
from rust_recovery_fixture import main, targets
from test_rust_accounts import rotate
from test_rust_saved import forget, metadata


async def flapping(owner, host):
    """Deadlines stay relative to the *first* loss even after rapid successful verifications."""
    first = await host.lose()
    observed = []
    for i in range(5):
        try:
            attempt = await host.auth.next(timeout=40)
        except TimeoutError:
            status = await host.status(owner)
            raise AssertionError(
                ("missing retry", i + 1, status["state"], status["progress"], status["errorCode"])
            ) from None
        observed.append(round(attempt - first, 2))
        await host.online(owner)
        check(len(host.auth) == i + 2, "parallel SSH retries")
        print("verified retry offsets", observed, flush=True)
        await host.lose()
        if i < 4:
            try:
                await host.wait_for(owner, "connecting", progress="waiting")
            except TimeoutError:
                status = await host.status(owner)
                raise AssertionError(
                    ("missing wait", i + 1, status["state"], status["progress"], status["errorCode"])
                ) from None
    failed = await host.wait_for(owner, "failed")
    await host.explicit(owner)
    check(len(host.auth) == 7, "explicit attempt has its own budget")
    return observed, failed["errorCode"]


async def stable(owner, host):
    await host.lose()
    await host.auth.next()
    await host.online(owner)
    await asyncio.sleep(30.5)
    loss = await host.lose()
    offset = await host.auth.next(timeout=10) - loss
    await host.online(owner)
    print("verified first retry after 30s stable", round(offset, 2), flush=True)
    return offset


async def remove_saved(owner, host):
    revision = (await metadata(owner, host.base))["revision"]
    await host.lose()
    await host.wait_for(owner, "connecting", progress="waiting")
    success(await forget(owner, host.base, revision))
    await asyncio.sleep(3.5)
    check(len(host.auth) == 1 and not await metadata(owner, host.base), "stale saved credential reused")


async def schedule(root, server, url):
    async with targets(root, 3) as hosts:
        with server() as (initial, cert, _):
            async with login(url, cert.parent, initial) as owner:
                await rotate(owner, initial, secrets.token_urlsafe(24))
                for host in hosts:
                    await host.enroll(owner)
                (observed, error), reset, _ = await asyncio.gather(
                    flapping(owner, hosts[0]), stable(owner, hosts[1]), remove_saved(owner, hosts[2])
                )
                print("final recovery state", error, flush=True)
                check(abs(reset - 3) < 1, "stable connection did not reset backoff")
                check(
                    all(
                        -0.1 < actual - expected < 1.25
                        for actual, expected in zip(observed, (3, 5, 15, 30, 60), strict=True)
                    ),
                    ("absolute deadlines", observed, error),
                )
                check(error == "codex_recovery_exhausted", "final verified loss")
                check(len(hosts[2].auth) == 1, "late stale credential use")


if __name__ == "__main__":
    main(__doc__, {"schedule": schedule})
