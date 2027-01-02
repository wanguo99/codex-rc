"""Distinct D observations on 023, retaining the 022 same-window and spare-attempt inputs."""

from hashlib import sha256

from batch import ROOT, git, require
import import_022_margin as same_device
import import_022_trigger as trigger
import import_022_window as negative
import import_023 as current
from timing_review import change

HISTORICAL = "360fdc31871a7636568d6c8374f3cca6508ae89c"


def earlier(source, adapt):
    require(sha256(source).hexdigest() == current.VERIFY, "Review 023 fixture")
    prior = git(ROOT, "show", HISTORICAL + ":" + current.FILE)
    require(sha256(prior).hexdigest() == current.previous.VERIFY, "Review 022 fixture")
    return adapt(prior)


def spare(source):
    return earlier(source, same_device.margin)


def exhausted(source):
    return earlier(source, negative.observe)


def account(source):
    text = source.decode()
    start = '        host.account = "different"'
    text = change(
        text,
        start,
        '        previous, reads = host.account, len(host.calls("account/read"))\n'
        '        print("IMPORT initial", int(status["errorCode"] == VERIFY_IMPORT), '
        "len(host.auth), len(host.paths), flush=True)\n" + start,
    )
    grant = '    check(extended_grant(state) == (*grant[:-1], operation), "H075 cannot transfer the original grant")'
    text = change(
        text,
        grant,
        grant
        + """
    check(previous != host.account and len(host.calls("account/read")) > reads, "fresh changed account")
    check(manual["connectionEpoch"] and operation is None, "manual operation without grant transfer")
    print("IMPORT changed", 1, len(host.auth), len(host.paths), int(extended_grant(state)[-1] is None), flush=True)""",
    )
    anchor = '            check(len(host.auth) == len(host.paths) == 1, "no inherited extended recovery")'
    return change(
        text,
        anchor,
        anchor
        + '\n            check(not status["connectionEpoch"], "no changed account epoch")'
        + '\n            print("IMPORT restart", int(status["errorCode"]==VERIFY_IMPORT), '
        + "len(host.auth), len(host.paths), flush=True)",
    )


CONTROLS = {
    "login": ("pending_check", trigger.login),
    "stop": ("pending_check", trigger.stop),
    "account": ("changed_account", account),
    "spare": ("temporary_check", spare),
    "exhausted": ("temporary_check", exhausted),
}


if __name__ == "__main__":
    raise SystemExit(current.run(current.parse(__doc__), CONTROLS, __file__))
