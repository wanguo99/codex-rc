"""F24-100. Synthetic failures plus optional read-only Linux candidate validation."""

import base64
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest

from rust_candidate_assets import Notices, digest, npm_package, provenance, verify_public
from rust_candidate_inventory import REGISTRY, compiler_artifacts, crate, embedded, inspect, sections


class PackageTests(unittest.TestCase):
    def setUp(self):
        private = tempfile.TemporaryDirectory(dir=os.environ["TMPDIR"])
        self.addCleanup(private.cleanup)
        self.root = Path(private.name)

    def npm(self, *, license_text=True):
        folder = self.root / "node_modules/demo"
        folder.mkdir(parents=True)
        files = {"package.json": b'{"name":"demo","version":"1","license":"MIT"}', "index.js": b"source"}
        if license_text:
            files["LICENSE"] = b"synthetic text"
        buf = BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as stream:
            for name, content in files.items():
                (folder / name).write_bytes(content)
                info = tarfile.TarInfo("package/" + name)
                info.size = len(content)
                stream.addfile(info, BytesIO(content))
        sha = hashlib.sha512(buf.getvalue())
        key = sha.hexdigest()
        archive = self.root / key[:2] / key[2:4] / key[4:]
        archive.parent.mkdir(parents=True)
        archive.write_bytes(buf.getvalue())
        return dict(
            version="1",
            license="MIT",
            resolved="https://registry.npmjs.org/demo/-/demo-1.tgz",
            integrity="sha512-" + base64.b64encode(sha.digest()).decode(),
        )

    def test_locked_npm_source_version_license_and_payload(self):
        entry = self.npm()

        def audit(**changes):
            return npm_package(self.root, "node_modules/demo", entry | changes, self.root)

        self.assertEqual(audit()[1], {"LICENSE": b"synthetic text"})
        for change in (
            dict(version="2"),
            dict(resolved="file:local"),
            dict(license=None),
            dict(license="ISC"),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit(**change)
        with self.assertRaisesRegex(ValueError, "package path"):
            npm_package(self.root, "node_modules/../demo", entry, self.root)
        source = self.root / "node_modules/demo/index.js"
        source.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Changed installed file"):
            audit()
        source.unlink()
        source.symlink_to("LICENSE")
        with self.assertRaisesRegex(ValueError, "regular file"):
            audit()

    def test_missing_npm_notice(self):
        with self.assertRaisesRegex(ValueError, "Missing npm notice"):
            npm_package(self.root, "node_modules/demo", self.npm(license_text=False), self.root)

    def cargo(self, *, declaration=True, text=True):
        folder = self.root / "demo-1.2.3"
        folder.mkdir()
        manifest = b'[package]\nname="demo"\nversion="1.2.3"\n'
        if declaration:
            manifest += b'license="MIT"\n'
        files = {"Cargo.toml": manifest, "src/lib.rs": b"// example"}
        if text:
            files["LICENSE"] = b"synthetic license"
        checks = {"package": "a" * 64, "files": {k: digest(v) for k, v in files.items()}}
        for name, body in files.items():
            (folder / name).parent.mkdir(exist_ok=True)
            (folder / name).write_bytes(body)
        (folder / ".cargo-checksum.json").write_text(json.dumps(checks))
        return folder, dict(name="demo", version="1.2.3", source=REGISTRY, checksum=checks["package"])

    def test_cargo_wrong_version_checksum_source_and_modified_notice(self):
        folder, lock = self.cargo()
        review = Notices()
        crate(folder, lock, review)
        self.assertIn("rust/demo@1.2.3", review.components)
        for change in (dict(version="1.2.4"), dict(source="git+invalid"), dict(checksum="b" * 64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                crate(folder, lock | change, Notices())
        (folder / "LICENSE").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Vendor checksum mismatch"):
            crate(folder, lock, Notices())

    def test_missing_cargo_license_text(self):
        with self.assertRaisesRegex(ValueError, "Missing license text"):
            crate(*self.cargo(text=False), Notices())

    def test_missing_cargo_license_declaration(self):
        with self.assertRaisesRegex(ValueError, "Missing license declaration"):
            crate(*self.cargo(declaration=False), Notices())

    def test_shared_notice_content_keeps_both_sources(self):
        notices = Notices()
        for tag in ["current", "previous"]:
            notices.add(tag + "/demo@1", {"LICENSE": b"synthetic\r\n"})
        report = notices.report()
        self.assertEqual(report["textsBySha256"], {digest(b"synthetic\r\n"): "synthetic\r\n"})
        self.assertEqual(len(report["components"]), 2)
        with self.assertRaisesRegex(ValueError, "Empty notice"):
            notices.add("other", {"LICENSE": b" "})

    def test_public_notice_font_and_inline_font(self):
        files = {}
        for name, data in {
            "node_modules/pele/LICENSE": b"icons",
            "node_modules/@xterm/xterm/LICENSE": b"terminal",
            "node_modules/@xterm/addon-fit/LICENSE": b"addon",
            "public/assets/pele-license.txt": b"icons",
            "public/assets/xterm-license.txt": b"terminal\naddon",
            "node_modules/katex/dist/fonts/KaTeX_Test.woff2": b"font",
            "node_modules/katex/dist/fonts/KaTeX_Tiny.woff2": b"tiny",
            "dist/assets/math.css": b"url(data:font/woff2;base64,dGlueQ==)",
        }.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if name.startswith(("public/", "dist/")):
                files[name.split("/", 1)[1]] = digest(data)
        installed = {str(p.relative_to(self.root)) for p in self.root.rglob("*.woff2")}
        face = "assets/KaTeX_Test-12345678.woff2"
        files[face] = digest(b"font")
        self.assertEqual(len(verify_public(self.root, files, installed)), 2)
        for key in ("assets/pele-license.txt", "assets/xterm-license.txt", face):
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify_public(self.root, files | {key: digest(b"other")}, installed)
        with self.assertRaisesRegex(ValueError, "Incomplete KaTeX"):
            verify_public(self.root, {k: v for k, v in files.items() if not k.endswith(".css")}, installed)

    def test_wrong_candidate_digest_or_layout(self):
        path = self.root / "binary"
        path.write_bytes(b"unrelated")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            inspect(path, "b" * 40, "a" * 64, self.root)
        with self.assertRaisesRegex(ValueError, "Linux x64"):
            sections(path.read_bytes())

    def test_compiler_artifacts_must_match_graph_and_installed_executable(self):
        binary = self.root / "codex-rc"
        binary.write_bytes(b"fixture")
        log = self.root / "cargo.jsonl"
        rust = {"version": "1", "packages": {"demo-1.2.3": {}}}
        dependency = {"reason": "compiler-artifact", "package_id": REGISTRY + "#demo@1.2.3"}
        root = {
            "reason": "compiler-artifact",
            "package_id": f"path+{Path('rust').resolve().as_uri()}#codex-rc@1",
            "executable": str(binary),
            "target": {"kind": ["bin"], "name": "codex-rc"},
        }
        complete = {"reason": "build-finished", "success": True}

        def verify(*rows):
            log.write_text("".join(json.dumps(row) + "\n" for row in rows))
            return compiler_artifacts(log, rust, binary, digest(b"fixture"))

        self.assertEqual(verify(dependency, root, complete), ["demo-1.2.3"])
        for rows in [
            (root, complete),
            (dependency, root),
            (dependency, root, complete | {"success": False}),
            (dependency | {"package_id": REGISTRY + "#demo@2.0.0"}, root, complete),
        ]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                verify(*rows)
        binary.write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "executable differs"):
            verify(dependency, root, complete)


class RetentionTests(unittest.TestCase):
    def test_two_sources_require_complete_matched_provenance(self):
        name = "assets/prior-12345678.js"
        shared = "assets/common-12345678.css"
        prior = {name: "a", name + ".gz": "packed", shared: "b", "index.html": "old"}
        now = prior | {"index.html": "new", "assets/current-12345678.js": "c"}
        current, previous = "a" * 40, "b" * 40
        manifest = dict(
            commit=current,
            previousCommit=previous,
            previousIndexSha256="old",
            shared=[dict(name=shared[7:], sha256="b")],
            retained=[dict(name=name[7:], sha256="a")],
        )
        self.assertEqual(
            provenance(now, manifest, current, prior, previous), {name: "retained", shared: "shared"}
        )
        for files, data, source in [
            (now, manifest, None),
            (now, None, prior),
            (now, manifest | {"previousIndexSha256": "changed"}, prior),
            (now, manifest | {"retained": []}, prior),
            (now, manifest | {"shared": manifest["retained"]}, prior),
            (now | {name: "other"}, manifest, prior),
            (now | {name + ".gz": "other"}, manifest, prior),
        ]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                provenance(files, data, current, source, previous)


class ElfTests(unittest.TestCase):
    def test_relocated_slices_and_digest(self):
        name = b"index.html"
        content = b"<html>fixture</html>"
        row = struct.pack(
            "<6Q32sqQQ", 0, len(name), 1, 0, 1, 0, hashlib.sha256(content).digest(), -1, 0, len(content)
        )
        pointers = struct.pack("<QQqQQq", 1000, 8, 800, 1088, 8, 800 + len(name))
        elf = {".data.rel.ro": (1000, row), ".rodata": (800, name + content), ".rela.dyn": (0, pointers)}
        self.assertEqual(embedded(elf), {"index.html": digest(content)})
        with self.assertRaisesRegex(ValueError, "Changed embedded content"):
            embedded(elf | {".rodata": (800, name + content.upper())})
        with self.assertRaisesRegex(ValueError, "Invalid embedded slice"):
            embedded(elf | {".rela.dyn": (0, pointers[:24])})

    @unittest.skipUnless(os.environ.get("RUST_CANDIDATE_BINARY"), "requires offline Linux candidate")
    def test_actual_binary_matches_every_file_and_rejects_corruption(self):
        data = Path(os.environ["RUST_CANDIDATE_BINARY"]).read_bytes()
        root = Path("frontend/dist")
        actual = embedded(sections(data))
        self.assertEqual(
            actual, {str(p.relative_to(root)): digest(p.read_bytes()) for p in root.rglob("*") if p.is_file()}
        )
        notice = (root / "assets/pele-license.txt").read_bytes()
        changed = data.replace(notice, b"!" + notice[1:])
        with self.assertRaisesRegex(ValueError, "Changed embedded content"):
            embedded(sections(changed))


if __name__ == "__main__":
    unittest.main()
