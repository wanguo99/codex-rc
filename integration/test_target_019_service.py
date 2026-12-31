"""Keep the exact 019 H079 wording, route identity, and denial evidence independently checked."""

from hashlib import sha256
import json
import shutil
import subprocess
import unittest

from batch import BE, FE, ROOT, git
import target_019_service as candidate
import target_019_service_packages as packaged
import target_019_service_runtime as runtime


class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins, cls.ids = candidate.reviewed(candidate.IDENTITY)

    def test_exact_contract_delta(self):
        self.assertEqual(len(self.ids), 114)
        path = ":" + candidate.service.CONTRACT
        prev = git(ROOT, "show", candidate.service.INVENTORY + path)
        now = git(ROOT, "show", self.pins["main"] + path)
        candidate.route_comparison(prev, now)
        for invalid in [
            prev,
            now + b"\n",
            now.replace(b"H079", b"H078"),
            now.replace(b"/status", b"/changed", 1),
            now.replace(b"import_verification_required", b"stale"),
        ]:
            with self.assertRaises(ValueError):
                candidate.route_comparison(prev, invalid)

    def test_verifier_provenance_and_strict_input(self):
        raw = git(ROOT, "show", self.pins[BE] + ":scripts/rust_matrix.py")
        checked = candidate.verifier(raw)
        compile(checked, "<checked>", "exec")
        self.assertIn(candidate.CURRENT, checked)
        self.assertIn(candidate.PREVIOUS, checked)
        self.assertIn("locks[path] == expected", checked)
        self.assertIn("fingerprint(result) == HTTP_SHA256", checked)
        with self.assertRaises(ValueError):
            candidate.verifier(raw + b" ")
        for ref, digest in [
            (candidate.service.INVENTORY, candidate.PREVIOUS),
            (self.pins["main"], candidate.CURRENT),
        ]:
            raw = git(ROOT, "show", ref + ":" + candidate.service.CONTRACT)
            self.assertEqual(sha256(raw).hexdigest(), digest)
            for item in map(json.loads, raw.splitlines()):
                if item["id"] == "H079":
                    self.assertEqual(item["transport"], ["GET /api/v2/targets/{target_id}/status"])

    def test_h101_aligned_rejection_and_no_second_chunk(self):
        raw = git(ROOT, "show", self.pins[BE] + ":scripts/test_rust_project_boundary.py")
        compile(candidate.project_probe(raw), "<project>", "exec")
        with self.assertRaises(ValueError):
            candidate.project_probe(raw + b" ")
        data = "INT H101 0 0 503 1 1\nINT H101 1 1 503 1 1\nINT H101 1 0 403 1 1"
        row = candidate.project_observations(data)
        self.assertEqual((row["python"], row["rust"], row["rustShort"]), (503, 403, 503))
        for invalid in [data.splitlines()[0], data.replace("403 1", "403 0"), data + "\n" + data]:
            with self.assertRaises(ValueError):
                candidate.project_observations(invalid)

    def test_packaged_denials_need_process_and_route_proof(self):
        def record(line):
            return (
                line
                + "\nINT packaged\nPASS: 10 v2 HTTP operations validated against the reference route models\n"
            ).encode()

        for case, line, expected in [
            ("H091", "INT held 404 200 0", 404),
            ("H101", "INT H101 0 0 503 1 1", 503),
        ]:
            raw = record(line)
            self.assertEqual(packaged.observe(case, raw)[case], expected)
            for bad in [
                raw.replace(b"INT packaged", b""),
                raw.replace(b"PASS: 10", b"PASS: 0"),
                record(line + "\n" + line),
                record(line[:-1] + ("1" if case == "H091" else "0")),
            ]:
                with self.assertRaises(ValueError):
                    packaged.observe(case, bad)

    def test_overlap_needs_every_owner_session_case(self):
        raw = (
            "".join(f"{packaged.DIFFERENCE}\nINT packaged\nINT H029 {mode}\n" for mode in packaged.MODES)
            + "PASS: 8 v2 HTTP operations validated against the reference route models\n"
        )
        row = packaged.observe("H029", raw.encode())
        self.assertEqual(row["processes"], 3)
        self.assertNotEqual(row["recent"], row["delayed"])
        for bad in [
            raw.replace(packaged.DIFFERENCE, "", 1),
            raw.replace("account\n", "anonymous\n"),
            raw.replace("INT packaged", "", 1),
        ]:
            with self.assertRaises(ValueError):
                packaged.observe("H029", bad.encode())

    def test_archive_identity_and_missing_results(self):
        def serialized(row):
            return (json.dumps(row, separators=(",", ":")) + "\n").encode()

        folder = ROOT / "docs/acceptance/019"
        matrix = json.loads((folder / "matrix.json").read_bytes())
        flights = set()
        for line in (folder / "service-runs.jsonl").read_text().splitlines():
            flight = json.loads(line)
            name = flight["flight"]
            self.assertNotIn(name, flights)
            flights.add(name)
            report, data = flight["report"], flight["observed"]
            self.assertEqual(sha256(serialized(report)).hexdigest(), flight["receipt"])
            self.assertEqual(report["batch"], matrix["batch"])
            self.assertEqual(report["pins"], self.pins)
            self.assertEqual(report["contract"], candidate.CURRENT)
            self.assertEqual(data.keys(), report["evidence"].keys())
            for source, contents in data.items():
                self.assertTrue(contents)
                h = sha256(b"".join(map(serialized, contents))).hexdigest()
                self.assertEqual(h, report["evidence"][source])
                for item in contents:
                    g = item.get("group", item.get("pair"))
                    self.assertIn(g, report["groups"])
                    actual = matrix["groups"][g]
                    self.assertEqual(item["batch"], matrix["batch"])
                    self.assertEqual(item["web"], actual["frontendSha256"])
                    self.assertEqual(item["run"], actual["run"])
                    if source == "ui.jsonl":
                        other = matrix["groups"][{"A": "C", "B": "D"}[g]]
                        self.assertEqual((item["peer"], item["web"]), (other["run"], other["frontendSha256"]))
                        self.assertEqual(
                            item["accepted"],
                            not item["exit"] and candidate.ui.check(item["case"], item["observation"]),
                        )
                        continue
                    self.assertEqual(item["binary"], actual["binarySha256"])
                    if "matrixSource" in item:
                        self.assertEqual(
                            item["matrixSource"][:2], [self.pins[BE], self.pins["main" if g == "C" else FE]]
                        )
                        self.assertEqual(report["sourceVerifier"], candidate.VERIFIER)
                        self.assertEqual(report["originalVerifier"], candidate.PREVIOUS)
            mode = report["mode"]
            if mode in ("held", "project", "import", "upgrade"):
                filename = {"import": "import-ui"}.get(mode, mode) + ".json"
                (item,) = data[filename]
                expected = item["matched"] if mode in ("held", "project") else item["accepted"]
                self.assertEqual(report["exit"], int(not expected))
            elif mode == "identity":
                (service,) = data["service.json"]
                self.assertEqual(service["suites"], list(candidate.IDENTITY))
                self.assertEqual(service["results"]["initialFailures"], [])
                self.assertEqual(len(set(flight["importCases"])), 14)
                self.assertEqual(flight["fleet"].count(packaged.DIFFERENCE), 3)
                self.assertIn("PASS Rust overlap_api_key", flight["fleet"])
            else:
                key, count = {
                    "api": ("contrast.jsonl", 10),
                    "ui": ("ui.jsonl", 10),
                    "packaged": ("packages.jsonl", 6),
                }[mode]
                self.assertEqual(len({(r["group"], r["case"]) for r in data[key]}), count)
                self.assertFalse(report["exit"])
        required = {"apiAB", "apiCD", "upgradeA", "upgradeB", "ui", "packageAB"}
        required.update(k + g for k in ("held", "project", "identity", "import") for g in "CD")
        self.assertEqual(required, flights)

    def test_service_and_user_visible_outcomes_stay_separate(self):
        folder = ROOT / "docs/acceptance/019"
        runs = {
            flight["flight"]: flight
            for flight in map(json.loads, (folder / "service-runs.jsonl").read_text().splitlines())
        }
        failed = {k for k, v in runs.items() if v["report"]["exit"]}
        self.assertEqual(failed, {"upgradeB", "importD", "heldC", "heldD", "projectC", "projectD"})
        python = {
            (r["group"], r["case"]): r["observation"] for r in runs["packageAB"]["observed"]["packages.jsonl"]
        }
        for g, h in (("A", "C"), ("B", "D")):
            with self.subTest(python=g, rust=h):
                self.assertEqual(python[g, "H029"]["recent"], [None] * 3)
                self.assertEqual(python[g, "H029"]["delayed"], [1, 1, 2])
                held = runs["held" + h]["observed"]["held.json"][0]["observations"]
                self.assertEqual(held["Python"], dict(H091=404, H092=200, nativeReplies=0))
                self.assertEqual(held["Rust"], dict(H091=503, H092=200, nativeReplies=0))
                for k, v in held["Python"].items():
                    self.assertEqual(python[g, "H091"][k], v)
                upload = runs["project" + h]["observed"]["project.json"][0]["observations"]
                self.assertEqual(
                    upload,
                    dict(python=503, rust=403, rustShort=503, onlyOffsetZero=True, unchangedFiles=True),
                )
                self.assertEqual(python[g, "H101"]["H101"], upload["python"])
                upgrade = runs["upgrade" + g]["observed"]["upgrade.json"][0]
                imported = runs["import" + h]["observed"]["import-ui.json"][0]
                self.assertEqual(upgrade["observation"], imported["observation"])
                for result in (upgrade, imported):
                    self.assertEqual(result["exit"], 0)
                    self.assertEqual(result["accepted"], g == "A")
                    self.assertEqual(
                        result["observation"],
                        dict(
                            step=6,
                            code=1,
                            expected=int(g == "A"),
                            fallback=int(g == "B"),
                            reconnect=1,
                            blocked=0,
                            errors=0,
                        ),
                    )

    def test_source_negative_controls(self):
        report = json.loads((ROOT / "docs/acceptance/019/service-runtime.json").read_bytes())
        self.assertEqual(report["pins"], self.pins)
        self.assertEqual(report["fixture"], runtime.PIN)
        self.assertTrue(report["complete"])
        self.assertEqual(report["exit"], 0)
        self.assertEqual(len(set(report["tests"])), 28)
        for module, (expected, _, cases) in runtime.RELATED.items():
            self.assertEqual(report["identity"][module], expected)
            self.assertTrue(set(cases) <= set(report["tests"]))
        self.assertIn("test_import_manual_disconnect_remains_offline", report["tests"])
        self.assertIn("test_import_disabled_policy_remains_offline", report["tests"])

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_only_details_requests_count(self):
        code = candidate.import_browser()
        self.assertIn("statusReads.indexOf(r.request())>=prior", code)
        self.assertIn("manual.status()===202", code)
        subprocess.run(["node", "--input-type=module", "--check"], input=code.encode(), check=True)


if __name__ == "__main__":
    unittest.main()
