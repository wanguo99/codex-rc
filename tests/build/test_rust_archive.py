"""Synthetic predecessor and source checks need no P6 branch or external service."""

import unittest

from scripts.build import rust_archive as archive

SERVICE, WEB, PRIOR_SERVICE, PRIOR_WEB = (c * 40 for c in "abcd")
BINARY, PACKAGE, TREE, LOCK, OLD = (c * 64 for c in "12345")
ASSET = "assets/chunk-20261229.js"


class RustArchiveTests(unittest.TestCase):
    def setUp(self):
        self.info = dict(
            commit=SERVICE,
            rustCommit=SERVICE,
            webCommit=WEB,
            os="linux",
            arch="x86_64",
            buildProfile="update",
            apiVersion=2,
            coreSessionsOnly=True,
            frontendSha256=TREE,
            frontendFiles=10,
            exampleSha256=LOCK,
            updateKeySha256=OLD,
            sqliteVersion="3.54.1",
        )
        self.evidence = dict(
            sourceCommit=SERVICE,
            webCommit=WEB,
            profile="update",
            binarySha256=BINARY,
            packageInfoSha256=PACKAGE,
            frontendSha256=TREE,
            previousCommit=PRIOR_SERVICE,
            previousWebCommit=PRIOR_WEB,
            previousBinarySha256=OLD,
            sources={
                "rust-backend": dict(commit=SERVICE, path="rust", digest=BINARY),
                "rust-frontend": dict(commit=WEB, path="rust-frontend", digest=TREE),
            },
            locks=dict.fromkeys(
                (
                    "rust-frontend/package.json",
                    "rust-frontend/package-lock.json",
                    "rust-backend/Cargo.toml",
                    "rust-backend/Cargo.lock",
                    "requirements.lock",
                ),
                LOCK,
            ),
        )
        self.review = dict(
            commit=SERVICE,
            webCommit=WEB,
            previousCommit=PRIOR_WEB,
            requiresManualReview=True,
            packageSha256=BINARY,
        )
        self.origins = {ASSET: "retained"}
        self.manifest = dict(previousCommit=PRIOR_WEB, previousIndexSha256=OLD)
        self.inventory = dict(
            **self.review,
            frontend={"current": {}, "previous": {"indexSha256": OLD}},
            previousAssets=self.origins,
        )

    def test_independent_embedded_commits_and_resource_digest(self):
        def check(**changes):
            archive.check_package(self.info | changes, SERVICE, WEB, TREE, 10)

        check()
        for key, value in [
            ("webCommit", SERVICE),
            ("commit", WEB),
            ("rustCommit", WEB),
            ("coreSessionsOnly", 1),
            ("frontendSha256", OLD),
            ("frontendFiles", 11),
            ("buildProfile", "unknown"),
            ("os", "windows"),
        ]:
            with self.subTest(field=key), self.assertRaises(archive.Rejected):
                check(**{key: value})

    def test_release_identity_and_lock_mismatch(self):
        def check(**changes):
            archive.check_evidence(self.evidence | changes, self.info, BINARY, PACKAGE, lambda path: LOCK)

        check()
        sources = self.evidence["sources"]
        wrong_web = sources["rust-frontend"] | {"commit": SERVICE}
        for field, value in [
            ("sourceCommit", WEB),
            ("webCommit", SERVICE),
            ("previousCommit", SERVICE),
            ("previousWebCommit", "missing"),
            ("previousBinarySha256", BINARY),
            ("dirty", True),
            ("trackedSourceModified", True),
            ("packageInfoSha256", BINARY),
            ("binarySha256", PACKAGE),
            ("sources", sources | {"rust-frontend": wrong_web}),
            ("locks", self.evidence["locks"] | {"rust-frontend/package-lock.json": TREE}),
            ("locks", self.evidence["locks"] | {"../unsafe": LOCK}),
        ]:
            with self.subTest(field=field), self.assertRaises(archive.Rejected):
                check(**{field: value})

    def test_build_keeps_dirty_snapshot_distinct_from_package(self):
        evidence = {k: v for k, v in self.evidence.items() if not k.startswith("previous")}
        for mode in ("package", "build"):
            info = self.info | {"buildProfile": mode}
            build = evidence | {"profile": mode, "dirty": mode == "build"}
            archive.check_evidence(build, info, BINARY, PACKAGE, lambda path: LOCK)
            with self.assertRaisesRegex(archive.Rejected, "Unexpected update"):
                archive.check_evidence(
                    build | {"previousCommit": PRIOR_SERVICE}, info, BINARY, PACKAGE, lambda path: LOCK
                )

    def history(self, **changes):
        values = dict(
            evidence=self.evidence,
            inventory=self.inventory,
            review=self.review,
            manifest=self.manifest,
            origins=self.origins,
            fingerprints=[ASSET],
        )
        archive.check_history(**(values | changes))

    def test_inventory_predecessor_is_the_prior_web(self):
        self.history()
        for name, record in (
            ("inventory", self.inventory),
            ("review", self.review),
            ("manifest", self.manifest),
        ):
            with self.subTest(name=name), self.assertRaises(archive.Rejected):
                self.history(**{name: record | {"previousCommit": PRIOR_SERVICE}})
        with self.assertRaises(archive.Rejected):
            self.history(manifest=self.manifest | {"previousIndexSha256": TREE})
        with self.assertRaises(archive.Rejected):
            self.history(origins={ASSET: "shared"})

    def test_service_only_update_has_no_previous_asset_inventory(self):
        self.evidence.update(previousWebCommit=WEB)
        self.inventory.update(previousCommit=None, frontend={"current": {}}, previousAssets={})
        self.review.update(previousCommit=None)
        self.history(manifest=None, origins={})
        with self.assertRaises(archive.Rejected):
            self.history()

    def test_independent_identical_workbenches_require_shared_assets(self):
        self.inventory.update(previousAssets={ASSET: "shared"})
        self.history(manifest=None, origins={})
        with self.assertRaises(archive.Rejected):
            self.history(manifest=None, origins={}, fingerprints=[ASSET, "assets/other-12345678.css"])
