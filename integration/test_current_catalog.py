"""No application, native peer or browser is run. Adapt only inert fixture fragments."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

import current_catalog as cat


WATCH = """class Samples:
    def advance(self,step):
        if step == "quiet":
            self.loaded = {SAVED}

    def verify(self, mode):
        scans = self.samples["after"][0] - self.samples["before"][0]
        if mode == "python":
            assert scans == 0
        else:
            assert scans > 0

script = "catalog_watch_pair.mjs"
"""
BACKOFF = """class Samples:
    def advance(self,step):
        if step == "stable":
            self.invalid = False

    def verify(self, mode):
        if mode == "rust":
            self.sequence = self.sequence[:1]
        else:
            assert len(self.failure_times) == 6 and self.held
            gaps = [t - s for s, t in zip(self.failure_times, self.failure_times[1:])]
            assert all(
                expected - 0.01 <= delay <= expected + 3
                for delay, expected in zip(gaps, (1, 2, 5, 10, 20), strict=True)
            )
            assert self.proved and not self.holding and not self.overlap
        self.verify_reads()

script = "catalog_backoff_pair.mjs"
"""
FILES = {
    "catalog_watch_pair.py": WATCH,
    "catalog_backoff_pair.py": BACKOFF,
    "catalog_watch_pair.mjs": """const rust = mode === 'rust'
    !!deviceId && !clients.has(deviceId)
  clients.add(deviceId)
  return { scoped, transition }
await pair(async () => {
  await signal('quiet')
  const duration = performance.now() - start
  rust ? 'W08-128.connection' : 'W08-128.stopped',
      '重新接入只核验...',
""",
    "catalog_backoff_pair.mjs": """  const initialVersion = version()
    !!id &&
  if (mode === 'rust') {
    check('W08-126.offline')
  }
  // Relative to the first invalid read.
  await new Promise((resolve) => setTimeout(resolve, 38500))
  for (const r of affected()) stale.push(await r.json())
    version() > initialVersion &&
      !stale.at(-1).loadedComplete &&
    if (p.epoch === first.epoch && p.loadedComplete && p.loadedIds.includes(id)) return true
      permit(q) &&
await pair(() => fixture(narrow, run, permit))
""",
}


def samples(name, backend):
    # Only the two synthetic, local class definitions above reach exec.
    context = {"ACTIVE": "current", "SAVED": "history"}
    exec(cat.adapt(name, FILES[name], backend), context)
    obj = context["Samples"]()
    obj.calls = lambda method: []
    return obj


def hashes(data):
    return {name: sha256(text.encode()).hexdigest() for name, text in data.items()}


class CatalogConditions(unittest.TestCase):
    def test_historical_control_and_current_stop_checks_are_distinct(self):
        old_watch = cat.LEGACY["legacy-discovery-watch"]
        self.assertTrue(cat.check_catalog("legacy-discovery-watch", old_watch))
        self.assertFalse(cat.check_catalog("catalog-watch", old_watch))
        self.assertFalse(cat.check_catalog("legacy-discovery-watch", cat.ASSERTIONS["catalog-watch"]))
        self.assertFalse(
            cat.check_catalog(
                "legacy-discovery-watch", [x.replace("stopped", "connection") for x in old_watch]
            )
        )
        self.assertTrue(cat.check_catalog("legacy-discovery-backoff", cat.ASSERTIONS["catalog-backoff"]))
        self.assertFalse(
            cat.check_catalog(
                "legacy-discovery-backoff", ["FE4.backoff.initial", "W08-126.offline", "FE3.account.scope"]
            )
        )
        self.assertFalse(cat.check_catalog("legacy-discovery-future", []))

    def test_stopping_does_not_depend_on_third_device(self):
        for backend in ("python", "rust"):
            host = samples("catalog_watch_pair.py", backend)
            loaded = ["current", "history"]
            host.samples = {"before": (7, loaded), "after": (7, loaded)}
            host.advance("quiet")
            host.verify(backend)
            for changed in ((8, loaded), (7, [*loaded, "current"])):
                host.samples["after"] = changed
                with self.assertRaises(AssertionError):
                    host.advance("quiet")
            host.samples["after"] = (7, loaded)
            for wrong in ((7, [*loaded, "history"]), (8, loaded), (8, [*loaded, "current"])):
                host.samples["again"] = wrong
                with self.assertRaises(AssertionError):
                    host.advance("again")
            host.samples["again"] = (8, [*loaded, "history"])
            host.advance("again")
            host.calls = lambda method: [{}]
            with self.assertRaises(AssertionError):
                host.verify(backend)

    def test_backoff_requires_six_real_failures_and_a_serial_refresh(self):
        for backend in ("python", "rust"):
            host = samples("catalog_backoff_pair.py", backend)
            host.held = host.proved = host.invalid = True
            host.holding = host.overlap = False
            host.verify_reads = lambda: None
            host.failure_times = [0]
            with self.assertRaises(AssertionError):
                host.advance("stable")
            for times in ([0], [0, 1, 3, 8, 18, 38, 40], [0, 0.5, 3, 8, 18, 38], [0, 1, 3, 8, 18, 42]):
                host.failure_times = times
                with self.assertRaises(AssertionError):
                    host.verify(backend)
            host.failure_times = [0, 1, 3, 8, 18, 38]
            host.advance("stable")
            self.assertFalse(host.invalid)
            host.verify(backend)
            for name in ("held", "proved", "holding", "overlap"):
                with patch.object(host, name, not getattr(host, name)), self.assertRaises(AssertionError):
                    host.verify(backend)
            with self.assertRaises(AssertionError):
                host.verify("other")

    def test_scope_order_and_complete_device_evidence(self):
        self.assertEqual(cat.ASSERTIONS.keys(), cat.CATALOG.keys())
        for case, expected in cat.ASSERTIONS.items():
            self.assertTrue(cat.check_catalog(case, list(expected)))
            for i in range(len(expected)):
                self.assertFalse(cat.check_catalog(case, expected[:i] + expected[i + 1 :]))
                self.assertFalse(cat.check_catalog(case, expected[:i] + expected[i : i + 1] + expected[i:]))
            self.assertFalse(cat.check_catalog(case, expected[::-1]))
        watch = cat.ASSERTIONS["catalog-watch"]
        self.assertEqual(watch.count("FE3.account.scope"), 3)
        self.assertLess(watch.index("W08-128.stopped"), watch.index("FE4.watch.client.3"))
        self.assertLess(watch.index("FE4.watch.client.3"), watch.index("W08-129"))
        for case, old, new in (
            ("catalog-watch", "W08-128.stopped", "W08-128.connection"),
            ("catalog-backoff", "W08-126.degraded", "W08-126.offline"),
        ):
            self.assertFalse(cat.check_catalog(case, [new if x == old else x for x in cat.ASSERTIONS[case]]))
        self.assertTrue(cat.check_catalog("catalog-round", []))
        self.assertFalse(cat.check_catalog("catalog-watch-unknown", []))


class CatalogSelector(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name).resolve()
        self.folder = self.src / cat.PAIRS
        self.folder.mkdir(parents=True)
        self.shared = {"helper.py": "helper"}
        self.common = {"shared.py": "shared"}
        for name, body in (FILES | self.shared).items():
            (self.folder / name).write_text(body)
        for name, body in self.common.items():
            (self.src / name).write_text(body)
        guard = patch.multiple(
            cat, COMMON=hashes(self.common), SHARED=hashes(self.shared), SOURCES=hashes(FILES)
        )
        guard.start()
        self.addCleanup(guard.stop)

    def test_independent_copies_never_change_history(self):
        for group in "ABCD":
            with self.subTest(group=group):
                cat.select_catalog(self.src, ["clients", *cat.CATALOG], group)
                backend = "python" if group in "AB" else "rust"
                for name, body in FILES.items():
                    self.assertEqual((self.folder / name).read_text(), body)
                    path = self.folder / ("int_" + name)
                    result = path.read_text()
                    self.assertIn(backend, result)
                    if path.suffix == ".py":
                        self.assertIn(path.with_suffix(".mjs").name, result)
                        self.assertNotIn("self.sequence = self.sequence[:1]", result)
                    elif "watch" in name:
                        self.assertLess(result.index("'W08-128.stopped'"), result.index("signal('again')"))
                        for item in (
                            "page.isClosed()",
                            "!clients.has(deviceId)",
                            "last.live.threads[0].id === history",
                            "clients.size === 2",
                            "clients.size === 3",
                            "last.live.epoch === epoch",
                        ):
                            self.assertIn(item, result)
                        self.assertNotIn("W08-128.connection", result)
                    else:
                        for item in (
                            "38500",
                            "permit(q)",
                            "r.request() === q",
                            "stale.every(same)",
                            "scoped(t) && current(p)",
                            "x-rc-device",
                        ):
                            self.assertIn(item, result)
                        self.assertNotIn("W08-126.offline", result)
                    path.unlink()

    def test_selection_and_drift_before_writing(self):
        for name in (
            self.src / "shared.py",
            self.folder / "helper.py",
            self.folder / "catalog_watch_pair.py",
        ):
            body = name.read_text()
            name.write_text("drift")
            with self.assertRaises(ValueError):
                cat.select_catalog(self.src, cat.CATALOG, "D")
            self.assertFalse(list(self.folder.glob("int_*")))
            name.write_text(body)
        cat.select_catalog(self.src, ["clients", "catalog-round"], "A")
        self.assertFalse(list(self.folder.glob("int_*")))
        cat.select_catalog(self.src, ["catalog-watch"], "C")
        self.assertEqual(
            {p.name for p in self.folder.glob("int_*")},
            {"int_catalog_watch_pair" + s for s in (".py", ".mjs")},
        )
        with self.assertRaises(ValueError):
            cat.select_catalog(self.src, cat.CATALOG, "C")
        self.assertFalse(list(self.folder.glob("int_catalog_backoff*")))

    def test_unknown_group_case_and_repository_are_rejected(self):
        for group, case in (("BC", "catalog-watch"), ("A", "catalog-backoff-future")):
            with self.assertRaises(ValueError):
                cat.select_catalog(self.src, [case], group)
        (self.src / ".git").mkdir()
        with self.assertRaises(ValueError):
            cat.select_catalog(self.src, cat.CATALOG, "C")
        self.assertFalse(list(self.folder.glob("int_*")))


if __name__ == "__main__":
    unittest.main()
