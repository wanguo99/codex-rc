"""INT-060. Cut two real H064 bodies, then allow recovery on the next GET."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

from batch import FE, ROOT, git, require
from candidate_controls import bound
import quota_body_023 as body
from scripts.build.common import digest

PREFIX = "scripts/frontend_acceptance/quota_limit_023_pair."


def replace(source, old, new):
    require(source.count(old) == 1, "Unexpected fixture layout")
    return source.replace(old, new)


FIRST = "e4482c2b6360c987949449e35cf90ee7c07b1d60"


def initial(file):
    return git(ROOT, "show", FIRST + ":" + str(file.relative_to(ROOT)))


def fixtures(first=False):
    """Derive additional test files only. The two upstream scripts and the dist stay intact."""
    pin = body.receipt_023.fixed("023")[FE]
    raw = {}
    for name, expected in body.FIXTURES.items():
        content = git(ROOT, "show", pin + ":" + name)
        require(sha256(content).hexdigest() == expected, "Review changed quota input")
        raw[Path(name).suffix] = content.decode()
    server = raw[".py"]
    for old, new in (
        ("fe13_quota_navigation_pair.mjs", Path(PREFIX + "mjs").name),
        ("self.reads != 1", "self.reads > 2"),
        ("self.reads == 2 and self.truncated == 1", "self.reads == 3 and self.truncated == 2"),
        (
            'len(self.calls("account/rateLimits/read")) <= 2',
            'len(self.calls("account/rateLimits/read")) <= 3',
        ),
        ("send, cut):", "send, cut, retry):"),
        ("send, self.cut)", "send, self.cut, self.reads == 2)"),
        ("== 200 and not cut.is_set()", "== 200 and cut.is_set() == retry"),
        ("len(payload) > 1 and not cut.is_set()", "len(payload) > 1 and cut.is_set() == retry"),
    ):
        server = replace(server, old, new)
    before, rest = raw[".mjs"].split("  if (mode === 'body') await signal('cut')")
    _, after = rest.split("await pair(() =>")
    before = replace(before, "if (q === reads[0]) events.cuts++", "if (reads.includes(q)) events.cuts++")
    script = Path(__file__).with_suffix(".mjs.in")
    fragment = initial(script).decode() if first else script.read_text()
    page = before + fragment + "await pair(() =>" + after
    return {PREFIX + "py": server.encode(), PREFIX + "mjs": page.encode()}


def run(args):
    copies = fixtures()
    hashes = {name: sha256(content).hexdigest() for name, content in copies.items()}

    def prepare(*params):
        src, env = body.paired.prepare(*params)
        for name, content in copies.items():
            with (src / name).open("xb") as stream:
                stream.write(content)
        return src, env

    def verify(src, info):
        body.verify(src, info)
        require(all(digest(src / k) == v for k, v in hashes.items()), "Changed double-cut test")

    execute = bound(
        body.run,
        paired=SimpleNamespace(prepare=prepare),
        verify=verify,
        PREFIX=PREFIX,
        FIXTURES=hashes,
        __file__=__file__,
    )
    code = execute(args)
    if code:
        return code
    from decision_service_results import load

    events = load(args.output / args.case / "body.out")["events"]
    from quota_rule_023 import evaluate, rule_exit

    return rule_exit(evaluate(events, gated=True))


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--browsers", type=Path, default=Path.home() / ".cache/ms-playwright")
    parser.add_argument("--case", choices=body.VIEWS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    args.matrix = args.matrix.resolve(strict=True)
    args.browsers = args.browsers.resolve(strict=True)
    if args.case:
        raise SystemExit(run(args))
    launch = bound(body.order_023.launch, __file__=__file__, JOBS=body.VIEWS)
    raise SystemExit(launch(args.matrix, args.output.absolute(), args.browsers))
