"""Check evidence boundaries for the no-W index without executing product code."""

from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from nonweb import (
    CATALOG,
    FE,
    origin,
    python_links,
    review_rows,
    rust_names,
    scripts,
    service_rows,
    supplement,
    web_tools,
)


class LinkTests(unittest.TestCase):
    def test_both_fixed_build_tool_sets_are_checked(self):
        pins = {"main": "a", FE: "b"}
        versions = {"vite": "7.3.8", "terser": "5.51.4", "@vitejs/plugin-vue": "6.0.10"}
        manifest = {"devDependencies": versions}
        packages = {"": manifest}
        for name, version in versions.items():
            archive = name.rsplit("/", 1)[-1] + "-" + version + ".tgz"
            packages["node_modules/" + name] = dict(
                version=version, resolved="local/" + archive, integrity="present"
            )
        sources = {}
        for commit, folder in (("a", "frontend"), ("b", "rust-frontend")):
            key = commit + ":" + folder
            sources[key + "/package.json"] = json.dumps(manifest).encode()
            sources[key + "/package-lock.json"] = json.dumps(dict(packages=packages)).encode()

        def check():
            locks = {k.split(":")[1]: sha256(v).hexdigest() for k, v in sources.items()}
            with patch("nonweb.git", side_effect=lambda root, cmd, key: sources[key]):
                return web_tools(pins, locks)

        self.assertEqual(check(), versions)
        for error in (dict(version="7.0.0"), dict(resolved="local/bad"), dict(integrity="")):
            changed = packages | {"node_modules/vite": packages["node_modules/vite"] | error}
            sources["b:rust-frontend/package-lock.json"] = json.dumps(dict(packages=changed)).encode()
            with self.assertRaises(ValueError):
                check()

    def test_unit_name_line_and_historical_status_stay_separate(self):
        base = dict(U="U0001", 关联F="F1|F2", 本批参考工程="通过", 补查F="—")
        fresh = dict(U="—", 关联F="—", 本批参考工程="通过", 补查F="F1|F3")
        result = python_links(
            [
                base,
                base | dict(U="U0002", 本批参考工程="跳过"),
                base | dict(U="U0003", 本批参考工程="仅历史名称"),
                fresh,
            ]
        )
        self.assertEqual(
            result["F1"], {"通过": ["U0001"], "跳过": ["U0002"], "仅历史名称": ["U0003"], "补查": ["5"]}
        )
        self.assertEqual(result["F3"], {"补查": ["5"]})
        self.assertNotIn("补查", result["F2"])
        for wrong in (
            fresh | dict(U="U0002"),
            fresh | dict(本批参考工程="跳过"),
            base | dict(本批参考工程="未知"),
        ):
            with self.assertRaises(ValueError):
                python_links([wrong])

    def test_only_explicit_script_references(self):
        loop = 'for t in one two; do .venv/bin/python -B "scripts/test_rust_$t.py"'
        other = 'for name in three; do .venv/bin/python -B "scripts/test_rust_${name}.py"'
        record = dict(
            locations=[
                "scripts/test_rust_list.py:1-20",
                "scripts/test_rust_list.py:28",
                "scripts/test_rust_list.py:0",
                "test_rust_near.py:9",
                "scripts/rust_thing.py:1",
            ],
            evidence=dict(
                command=" && ".join(
                    (
                        "scripts/test_rust_real.py",
                        "test_rust_name.py",
                        "scripts/test_rust_prefix.py.bak",
                        "../scripts/test_rust_other.py",
                        "scripts/test_rust_prefix.py-other",
                        "scripts/test_rust_*.py",
                        loop,
                        other,
                    )
                )
            ),
        )
        self.assertEqual(
            scripts(record),
            {
                "list": ["1-20", "28"],
                "real": ["命令"],
                "one": ["命令循环"],
                "two": ["命令循环"],
                "three": ["命令循环"],
            },
        )
        with self.assertRaises(ValueError):
            scripts(dict(locations=[], evidence=dict(command=loop.replace("$t", "$x"))))

    @patch("nonweb.script_lines", return_value=18)
    @patch(
        "nonweb.objects",
        side_effect=lambda commit: (
            {"s": "old", "t": "same"} if commit == "old" else {"s": "new", "t": "same", "u": "later"}
        ),
    )
    def test_pointer_is_relative_to_implementation(self, _objects, _lines):
        record = dict(commit="old")
        self.assertEqual(origin(record, "s", ["1-18"], "new"), "有变化")
        self.assertEqual(origin(record, "t", ["7"], "new"), "相同")
        self.assertEqual(origin(record, "u", ["命令循环"], "new"), "原提交无文件")
        for name, loc in (("u", "1"), ("s", "1-19"), ("s", "4-1")):
            with self.assertRaises(ValueError):
                origin(record, name, [loc], "new")

    def test_rust_module_scope_and_skips(self):
        source = {
            "rust/src/main.rs": "#[test]\nfn first() {}",
            "rust/src/net/mod.rs": "mod tests {\n  #[tokio::test()]\n  async fn x() {}\n}\n#[test]\nfn y() {}",
            "rust/src/net/time.rs": "#[test]\n#[ignore]\nfn z() {}",
            "rust/src/platform/windows.rs": "#[test]\nfn z() {}",
        }
        self.assertEqual(
            rust_names(source),
            {
                "first": ("rust/src/main.rs:2", "通过"),
                "net::tests::x": ("rust/src/net/mod.rs:3", "通过"),
                "net::y": ("rust/src/net/mod.rs:6", "通过"),
                "net::time::z": ("rust/src/net/time.rs:3", "默认跳过"),
                "platform::windows::z": ("rust/src/platform/windows.rs:2", "未编入 Linux"),
            },
        )
        for invalid in ("#[test]\n", "#[test]\nfn f() {}\n#[test]\nfn f() {}"):
            with self.assertRaises(ValueError):
                rust_names({"rust/src/a.rs": invalid})


class AttemptTests(unittest.TestCase):
    def setUp(self):
        proof = dict(run="first", binarySha256="a" * 64)
        self.matrix = dict(batch="one", groups={"C": proof, "D": proof | dict(run="second")})
        self.bad = dict(mode="initial", exit=1, log="a" * 64)
        self.good = dict(mode="adapted", exit=0, log="b" * 64, capture="c" * 64, samples=0)
        self.service = dict(
            **proof,
            batch="one",
            group="C",
            attempted=1,
            excluded=["soak"],
            inventory=CATALOG,
            attempts={"http": [self.bad, self.bad | dict(mode="repeat"), self.good]},
            initialFailures=["http"],
            adaptedPasses=["http"],
            remainingFailures=[],
            noHttpSamples=["http"],
        )

    def test_modes_and_zero_samples(self):
        expected = {"http": ["initial=1 repeat=1 adapted=0", "0"]}
        self.assertEqual(service_rows(self.service, self.matrix, "C", {"http"}), expected)
        other = self.service | dict(group="D", run="second")
        self.assertEqual(service_rows(other, self.matrix, "D", {"http"}), expected)
        pending = self.service | dict(
            attempts={"http": [self.bad]}, remainingFailures=["http"], noHttpSamples=[], adaptedPasses=[]
        )
        self.assertEqual(service_rows(pending, self.matrix, "C", {"http"}), {"http": ["initial=1", ""]})

    def test_invalid_history_or_different_group_is_rejected(self):
        histories = [
            [],
            [self.good],
            [self.bad, self.bad, self.good],
            [self.bad, self.good, self.good],
            [self.bad, self.good | dict(capture="")],
            [self.bad | dict(samples=0), self.good],
            [self.bad, self.good | dict(mode="other")],
        ]
        errors = [dict(attempts={"http": h}) for h in histories]
        errors += [dict(noHttpSamples=[]), dict(run="second"), dict(attempts={}), dict(initialFailures=[])]
        for error in errors:
            with self.subTest(fields=error), self.assertRaises(ValueError):
                service_rows(self.service | error, self.matrix, "C", {"http"})
        with self.assertRaises(ValueError):
            service_rows(self.service, self.matrix, "D", {"http"})


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            F="F01",
            名称="一",
            结论="未通过",
            C专项="one",
            Cargo定位="x:1",
            其他证据="direct.json",
            已核对范围="合成",
            缺口或适用限制="重试未通过",
        )

    def review(self, rows):
        tests = {"x": ("x:1", "通过"), "y": ("y:2", "默认跳过")}
        return review_rows(rows, {"F01": {"名称": "一"}}, {"one"}, tests, {"direct.json"})

    def test_review_covers_every_gap_once_and_refuses_unsupported_sources(self):
        self.assertEqual(self.review([self.row])[1], {"x:1": ["F01"]})
        invalid = [
            dict(名称="二"),
            dict(结论="全部通过"),
            dict(C专项="two"),
            dict(C专项="one|one"),
            dict(Cargo定位="y:2"),
            dict(其他证据="missing.json"),
            dict(已核对范围="—"),
        ]
        for rows in ([], [self.row, self.row], *([self.row | error] for error in invalid)):
            with self.assertRaises(ValueError):
                self.review(rows)

    def test_supplement_failures_cannot_be_replaced_with_success(self):
        data = dict(
            cases={"a": dict(feature="F01", status="ok"), "b": dict(feature="F01", status="failure")},
            counts={"ok": 1, "failure": 1},
        )
        review = self.review([self.row])[0]
        self.assertEqual(supplement(data, review)["F01"], {"ok": ["a"], "failure": ["b"]})
        for error in (dict(结论="部分验证"), dict(其他证据="—")):
            with self.assertRaises(ValueError):
                supplement(data, self.review([self.row | error])[0])


if __name__ == "__main__":
    unittest.main()
