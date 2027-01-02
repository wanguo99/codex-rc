"""Recheck H054 batch and item identities, preserving both original restart attempts."""

from argparse import ArgumentParser
from inspect import getsource
from pathlib import Path

import batch_restart_023 as base
from batch import require
import integrity_022
from candidate_controls import bound
from scripts.build.common import digest
from timing_review import change


def validate_identity(original, code, payload):
    keys = ("targetId", "batchId", "epoch", "action")
    member_keys = ("operationId", "threadId")
    if code == 200:
        assert all(payload[k] == original[k] for k in keys)
        assert len(payload["items"]) == len(original["items"]) == 2
        for before, after in zip(original["items"], payload["items"], strict=True):
            assert all(before[k] == after[k] for k in member_keys)
        assert payload["items"][0]["state"] == "confirmed"
        return
    assert code == 404
    ids = {original[k] for k in keys[:3]}
    ids.update(item[k] for item in original["items"] for k in member_keys)

    def check(value):
        if isinstance(value, dict):
            assert not set(value).intersection((*keys, *member_keys, "items"))
            for child in value.values():
                check(child)
        elif isinstance(value, list):
            for child in value:
                check(child)
        elif isinstance(value, str):
            assert not any(identifier in value for identifier in ids)

    check(payload)


def prepare(folder, group, pins):
    files = base.prepare(folder, group, pins)
    path = folder / (base.CASE + ".py")
    require(files[path.name] == "c380d4217cacad8e51da1cc9f730e011eafb376ab95cf17dca09429d30c567fb", "Probe")
    source = change(
        path.read_text(), "async def run(root):", getsource(validate_identity) + "\n\nasync def run(root):"
    )
    source = change(source, "saved.update(path=url,", "saved.update(original=original, path=url,")
    anchor = 'assert "x-rc-stub" not in result.headers'
    path.write_text(
        change(
            source,
            anchor,
            anchor
            + '\n                        validate_identity(saved["original"], result.status_code, result.json())',
        )
    )
    return files | {path.name: digest(path)}


def run(batch, matrix, folder):
    spec = integrity_022.PINS["022"][:2] if batch == "022" else (base.current.LOCK, base.current.ID)
    job = bound(
        base.decision_services.run,
        PINS={batch: (*spec, "D")},
        CASES=base.CASES,
        prepare=prepare,
        fixed=base.pins_for,
        observations=base.observe,
        conforms=base.conforms,
        __file__=__file__,
    )
    return job(batch, matrix, folder)


def verify(batch, matrix, folder, export):
    result, ok = bound(base.verify, prepare=prepare, __file__=__file__)(batch, matrix, folder)
    base.current.output(base.current.DOC / ("identity-" + batch + ".json"), result, export)
    return int(not ok)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("batch", choices=("022", "023"))
    parser.add_argument("matrix", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--read", action="store_true")
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    require(not args.export or args.read, "Export requires a verified run")
    values = (args.batch, args.matrix.resolve(strict=True), args.folder.absolute())
    raise SystemExit(verify(*values, args.export) if args.read else run(*values))
