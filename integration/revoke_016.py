"""Check the new request-based terminal test against the same stale reply used in 014."""

from hashlib import sha256

from batch import FE, ROOT, git, require
from candidate_controls import bound
from frontend_increment import reviewed, RECORDS
from review_016 import FRONT, change
import scope_012 as lab
from scripts.build.common import digest, read
import terminal_revoke as base
import terminal_revoke_probe as prior

LANE = "controls"
MODES = ("passive", "early", "late", "again")
COMMANDS = "commercial-ui/commands.test.mjs"
MOCK = base.SOURCES | {
    base.SUITE: "ec5667af72ee87b37d74580c51b0c44d825069eb9a750fef571e0bd8a63673b6",
    COMMANDS: "b91334b108eedc6dbd18641b9e512fc347ab0ac48d3c1b2c4c6c75c65b5fa8e0",
}
PUBLIC = ROOT / "docs/acceptance/016"


def original(name):
    body = git(ROOT, "show", f"{FRONT}:rust-{base.FE}/{name}")
    require(sha256(body).hexdigest() == MOCK[name], "Different 016 case")
    return body


def suite(mode):
    require(mode in MODES, "Unsupported observation")
    variant = "late" if mode == "again" else mode
    text = original(base.SUITE).decode()
    edits = [
        ("'../workspace/fixture.mjs'", f"'../{prior.FIXTURE}'\nimport {{ observe }} from './{prior.HELPER}'"),
        (
            "return { pane, entry, check, closed }",
            """return { pane, entry, check, closed, counters: () => ({
            connections, bytes, opens: controls.filter(Array.isArray).length,
            closes: controls.filter(x => x === 'close').length, total: controls.length,
            commands: ctx.commandWrites.length, lifecycle: ctx.lifecycleWrites.length,
            settings: ctx.settingsWrites.length,
        }) }""",
        ),
        (
            "async function publishRoster({ page, publish })",
            "async function publishRoster({ page, publish }, probe)",
        ),
        ("    publish()\n", "    publish()\n    probe?.release()\n"),
        (
            "return (await response.json()).items.find((row) => row.id === 'east')",
            """const row = (await response.json()).items.find((row) => row.id === 'east')
        probe?.select(response, row)
        return row""",
        ),
        (
            "        const { pane, entry, check, closed } = await terminal(ctx)",
            f"""        const probe = observe(ctx, '{variant}')
        const {{ pane, entry, check, closed, counters }} = await terminal(ctx)""",
        ),
        (
            "        check([open])\n        const closing",
            """        check([open])
        try {
          await probe.prepare(closed)
          const closing""",
        ),
        (
            "else if (change === 'revoked') east.manageable = false",
            "else if (change === 'revoked') { east.manageable = false; probe.mark() }",
        ),
        ("const fresh = await publishRoster(ctx)", "const fresh = await publishRoster(ctx, probe)"),
        (
            "await Promise.all([closing, pane.waitFor({ state: 'detached' })])\n        if (change",
            """await Promise.all([closing, pane.waitFor({ state: 'detached' })])
        probe.data.detached = true
        if (change""",
        ),
        (
            "        check([open, 'close'])\n      },\n      { terminal: true },\n    ),\n  )",
            """        check([open, 'close'])
        probe.data.checked = true
        } finally { await probe.finish(pane, counters) }
      },
      { terminal: true },
    ),
  )""",
        ),
    ]
    for before, after in edits:
        text = change(text, before, after)
    return text.encode()


def projected():
    require(original(base.FIXTURE) == base.original(base.FIXTURE), "Changed mock platform")
    return bound(prior.projected, MODES=MODES, suite=suite)()


def fingerprints():
    return dict(
        **lab.fingerprints(),
        mock=MOCK,
        probes={k: sha256(v).hexdigest() for k, v in projected().items()},
        inputs={
            k: digest(base.HERE / k)
            for k in (
                "terminal_revoke.py",
                "terminal_revoke_probe.py",
                "revoke_016.py",
                "review_016.py",
                "selection_015.py",
            )
        },
    )


def source():
    pins, pub = reviewed("016")
    require(
        pins[FE] == FRONT
        and read(PUBLIC / "freeze.json") == {k: pub[k] for k in ("batch", "versions", "snapshot")},
        "Different 016 matrix",
    )
    b = pub["groups"]["B"]
    require(b["frontendSha256"] == pub["groups"]["D"]["frontendSha256"], "Different Web builds")
    return dict(
        number="016",
        matrix=RECORDS["016"],
        pins=pins,
        freeze=read(PUBLIC / "freeze.json"),
        run=b["run"],
        web=b["frontendSha256"],
        **fingerprints(),
    )


def binding(matrix):
    meta = source()
    _, pub = reviewed("016")
    src = lab.context(matrix, meta["pins"])
    target, proof = lab.checked_group(matrix, src, "B")
    require(
        proof == pub["groups"]["B"]
        and src[0]["branches"] == pub["branches"]
        and src[1] == pub["sources"]
        and src[2] == meta["freeze"],
        "Different workspace",
    )
    served = lab.tls_files(target / "frontend/dist")
    require(
        served["publicFiles"] + sum(served["compressedFiles"].values()) == proof["frontendFiles"],
        "Missing Web files",
    )
    return {"B": target}, meta | dict(groups={"B": dict(web=meta["web"], served=served)})


def profiles(lane):
    require(lane == LANE, "Unknown lane")
    return ["B-chromium-commands"] + [f"B-{e}-{k}" for e in lab.ENGINES for k in ("original", *MODES)]


def arguments(lane, label):
    require(label in profiles(lane), "Unknown test")
    _, engine, mode = label.split("-")
    if mode == "commands":
        return engine, [
            "node",
            "--test",
            "--test-reporter=tap",
            "--test-concurrency=1",
            "--test-name-pattern=^W21-007 ",
            str(base.FE / COMMANDS),
        ]
    return base.command(engine, base.SUITE if mode == "original" else f"fe13/revoke-{mode}.test.mjs")


def verify(src, meta, group):
    require(group == "B", "Mock only")
    bound(base.verify, SOURCES=MOCK)(src, meta, group)
    for name, content in projected().items():
        path = src / base.FE / name
        require(path.resolve() == path, "Linked mock")
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(content)
        require(digest(path) == meta["probes"][name], "Changed mock controls")


if __name__ == "__main__":
    raise SystemExit(base.cli(LANE, globals()))
