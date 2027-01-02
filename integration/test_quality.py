"""Independent controls for incremental Web and Cargo observations."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from quality_results import rust_evidence, select_groups


def record(group):
    return dict(
        profile="config-" + group,
        frontendSha256="web" + group,
        binarySha256="bin" + group,
        run="matrix" + group,
        cacheKey=group,
        cacheHit=False,
    )


def transcript(group, run, test="test1"):
    lines = [f"config-{group} ctl dirty {run}", f"test {test} ... ok"]
    for name in ("python_reference", "signer_download_interop", "installed_probe", "signer_interop"):
        lines.append(f"test module::{name} ... ignored, opt-in")
    lines.append(
        "test result: ok. 1 passed; 0 failed; 4 ignored; 0 measured; 0 filtered out; finished in 1.23s"
    )
    return "\n".join(lines)


class RustPair(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.paths = {}
        self.logs = []
        self.matrix = dict(batch="m", kind="incremental", groups={k: record(k) for k in "CD"})
        for group in "CD":
            first = record(group)
            first.update(matrix="m", group=group, run="full" + group)
            self.paths[group] = folder / (group + ".json")
            if group == "C":
                first["separateBackend"] = dict(first, run="retryC")
            self.paths[group].write_text(json.dumps(first))
            for name in ["fullC", "retryC"] if group == "C" else ["fullD"]:
                path = folder / name
                path.write_text(transcript(group, name))
                self.logs.append(path)

    def verify(self, logs):
        return rust_evidence(self.paths, logs, self.matrix, "ctl")

    def test_independent_increment(self):
        self.assertEqual(select_groups(self.matrix, True), "CD")
        with self.assertRaises(ValueError):
            select_groups(self.matrix, False)
        full = dict(groups={k: record(k) for k in "ABCD"})
        self.assertEqual(select_groups(full, False), "ABCD")
        with self.assertRaises(ValueError):
            select_groups(full, True)
        self.matrix["groups"]["C"]["cacheHit"] = True
        with self.assertRaises(ValueError):
            select_groups(self.matrix, True)

    def test_backend_continuation_is_separate(self):
        self.assertEqual(
            [r["source"] for r in self.verify(self.logs)], ["initial", "separateBackend", "initial"]
        )
        for logs in (self.logs[:2], self.logs[::-1], self.logs + [self.logs[1]], [self.logs[0]] * 3):
            with self.assertRaises(ValueError):
                self.verify(logs)

    def test_different_test_names(self):
        self.logs[1].write_text(transcript("C", "retryC", "replacement"))
        with self.assertRaises(ValueError):
            self.verify(self.logs)

    def test_different_build(self):
        self.matrix["groups"]["D"]["binarySha256"] = "binC"
        with self.assertRaises(ValueError):
            self.verify(self.logs)
