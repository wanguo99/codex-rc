"""Synthetic adjacent inventories. No checkout, ledger or Git reader required."""

from copy import deepcopy
import json
import unittest

if __package__:
    from .rust_inventory_delta import compare
else:
    from rust_inventory_delta import compare


def fixture():
    # Deliberately choose a migration order different from lexical feature order.
    ids = [f"F{i // 100 + 1:02}-{i % 100 + 1:03}" for i in range(1442)]
    ids[:940] = reversed(ids[:940])
    actions = [f"W{i // 900 + 1:02}-{i % 900 + 1:03}" for i in range(7158)]
    ops = [f"H{i:03}" for i in range(1, 115)] + [f"E{i:02}" for i in range(10)]
    ops += [f"T{i:02}" for i in range(14)] + ["P01", "P02"]
    tasks = {
        k: dict(
            id=k,
            order=n,
            priority="P0",
            wave=1,
            origin="原始",
            depends=[],
            joint=[],
            operations=[],
            alsoDeclared=[],
            interactions=[],
            review=[],
            directChecks=False,
        )
        for n, k in enumerate(ids[:940], 1)
    }
    old = {
        "features/F*.jsonl": {k: dict(id=k, checks=[], flow="old") for k in ids},
        "acceptance/feature.jsonl": {k: dict(id=k, verdict="old") for k in ids},
        "interactions/W*.jsonl": {},
        "acceptance/interaction.jsonl": {},
        "mappings/interaction-feature.jsonl": {},
        "mappings/independent.jsonl": {k: dict(id=k, scope="old", contracts=[]) for k in ids[942:]},
        "mappings/operations.jsonl": {
            k: dict(id=k, owners=[ids[-1]], alsoDeclaredBy=[], calls=0, requires=0, examples=0) for k in ops
        },
        "contracts/web.jsonl": {k: dict(id=k, transport=["GET /" + k]) for k in ops},
        "gaps/tasks.jsonl": tasks,
        "gaps/priorities.jsonl": {k: dict(id=k, requires="-") for k in (f"P{i}" for i in range(7))},
        "gaps/focus.jsonl": {k: dict(id=k, features=[ids[-1]]) for k in (f"Q{i:02}" for i in range(1, 29))},
        "gaps/rust-snapshot.jsonl": {
            k: dict(id=k, status="未实现" if i < 940 else "待核对" if i < 942 else "已实现")
            for i, k in enumerate(ids)
        },
    }
    for i, key in enumerate(actions):
        row = dict(id=key, result="old", transport=[], requires=[], examples=[])
        verdict = dict(id=key)
        owners = [ids[i % 31 if i < 62 else i % 942]]
        if i == 0:
            owners.append(ids[30])
        if i < 7152:
            for owner in owners:
                if owner in tasks:
                    tasks[owner]["interactions"].append(key)
        else:
            row.update(life="已替换", successors=[actions[0]])
            verdict.update(follow=[actions[0]])
        old["interactions/W*.jsonl"][key] = row
        old["acceptance/interaction.jsonl"][key] = verdict
        old["mappings/interaction-feature.jsonl"][key] = dict(
            id=key, features=owners, corroboration=[[] for _ in owners]
        )

    new = deepcopy(old)
    for k in ids[:27] + ids[942:956]:
        new["features/F*.jsonl"][k]["flow"] = "new"
    for k in ids[:4]:
        new["features/F*.jsonl"][k]["checks"] = ["case"]
        new["gaps/tasks.jsonl"][k]["directChecks"] = True
    for k in ids[:3] + ids[942:944]:
        new["acceptance/feature.jsonl"][k].update(
            verdict="new", previous=old["acceptance/feature.jsonl"][k].copy()
        )
    for k in actions[:62] + actions[-1:]:
        new["interactions/W*.jsonl"][k]["result"] = "new"
    queue = deepcopy(new["gaps/tasks.jsonl"])
    for k in ids[940:942]:
        queue[k] = dict(id=k, priority="P5", wave=8, order=None, origin="分支补充", depends=[], joint=[])
    return old, new, queue, ids, actions


class DeltaTests(unittest.TestCase):
    def setUp(self):
        self.old, self.new, self.queue, self.ids, self.actions = fixture()

    def compare(self):
        return compare(self.old.__getitem__, self.new.__getitem__, self.queue)

    def test_whole_catalog_and_ordered_queue_are_distinct(self):
        result = self.compare()
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(result["changedFeatures"], sorted(self.ids[:27] + self.ids[942:956]))
        self.assertEqual(result["changedInteractions"], self.actions[:62])
        self.assertEqual(result["changedAcceptance"], sorted(self.ids[:3] + self.ids[942:944]))
        self.assertEqual(result["directChecks"], sorted(self.ids[:4]))
        self.assertEqual(result["affected"], self.ids[:31])
        self.assertEqual(list(result["reasons"]), result["affected"])
        for reason in (
            "feature.flow",
            "task.directChecks",
            "acceptance.verdict",
            self.actions[0] + ".result",
        ):
            self.assertIn(reason, result["reasons"][self.ids[0]])
        self.assertIn(self.actions[0] + ".result", result["reasons"][self.ids[30]])

    def test_unknown_inactive_owner(self):
        for rows in (self.old, self.new):
            rows["mappings/interaction-feature.jsonl"][self.actions[-1]]["features"] = ["unknown"]
        with self.assertRaisesRegex(ValueError, "未知"):
            self.compare()

    def test_unknown_operation(self):
        for rows in (self.old, self.new):
            rows["interactions/W*.jsonl"][self.actions[0]]["transport"] = ["H115"]
        with self.assertRaisesRegex(ValueError, "未知"):
            self.compare()

    def test_mapping_drift_and_duplicate_http_route(self):
        routes = self.new["contracts/web.jsonl"]
        routes["H002"]["transport"] = routes["H001"]["transport"]
        with self.assertRaisesRegex(ValueError, "关系变化"):
            self.compare()
        self.old["contracts/web.jsonl"] = deepcopy(routes)
        with self.assertRaisesRegex(ValueError, "HTTP"):
            self.compare()

    def test_reject_main_schedule_drift_and_queue_reordering(self):
        key = self.ids[0]
        self.new["gaps/tasks.jsonl"][key]["wave"] = 2
        with self.assertRaisesRegex(ValueError, "排期"):
            self.compare()
        self.new["gaps/tasks.jsonl"][key]["wave"] = 1
        self.queue[key] = self.queue.pop(key)
        with self.assertRaisesRegex(ValueError, "顺序"):
            self.compare()

    def test_unknown_dependency_in_supplement(self):
        self.queue[self.ids[940]]["depends"] = ["unknown"]
        with self.assertRaisesRegex(ValueError, "未知"):
            self.compare()

    def test_mixed_direct_checks_and_reassigned_operations(self):
        key = self.ids[0]
        self.queue[key]["directChecks"] = False
        with self.assertRaisesRegex(ValueError, "directChecks"):
            self.compare()
        self.queue[key]["directChecks"] = True
        for rows in (self.old, self.new):
            rows["mappings/operations.jsonl"]["H001"]["owners"] = [key]
        with self.assertRaisesRegex(ValueError, "operations"):
            self.compare()

    def test_false_direct_check_and_changed_acceptance_history(self):
        key = self.ids[0]
        self.new["features/F*.jsonl"][key]["checks"] = []
        with self.assertRaisesRegex(ValueError, "directChecks"):
            self.compare()
        self.new["features/F*.jsonl"][key]["checks"] = ["case"]
        self.new["acceptance/feature.jsonl"][key]["previous"]["verdict"] = "altered"
        with self.assertRaisesRegex(ValueError, "验收历史"):
            self.compare()

    def test_same_global_count_different_queue_impact(self):
        rows = self.new["features/F*.jsonl"]
        rows[self.ids[20]]["flow"] = "old"
        rows[self.ids[-1]]["flow"] = "new"
        with self.assertRaisesRegex(ValueError, "增量"):
            self.compare()

    def test_import_status_only_accepts_the_reviewed_h079_addition(self):
        before = self.new
        owners = self.ids[:6]
        before["mappings/operations.jsonl"]["H079"]["owners"] = owners + self.ids[-2:]
        for key in owners:
            before["gaps/tasks.jsonl"][key]["operations"] = ["H079"]
            self.queue[key]["operations"] = ["H079"]
        before["contracts/web.jsonl"]["H079"]["behavior"] = "原有说明"
        after = deepcopy(before)
        web = after["contracts/web.jsonl"]
        web["H079"]["behavior"] += (
            "。旧库导入后，所有者的离线连接缺少验证证明时，errorCode 返回 import_verification_required，"
            "提示「导入后需验证此连接」。手动断开或已禁用恢复时不显示此提示。只读查询不发起连接"
        )
        revision = {
            "id": "H079",
            "kind": "修订",
            "commit": "69cb0b49e2230e78218e8c73926cf8b380e8880d",
            "prior": {"behavior": "原有说明"},
        }

        def check():
            return compare(before.__getitem__, after.__getitem__, self.queue, import_status=revision)

        self.assertEqual(check()["affected"], owners)
        for row, field, wrong in (
            (web["H079"], "behavior", web["H079"]["behavior"] + "额外说明"),
            (web["H079"], "transport", ["GET /other"]),
            (web["H078"], "transport", ["GET /other"]),
            (revision, "prior", {"behavior": "伪造原值"}),
            (revision, "commit", "0" * 40),
            (after["features/F*.jsonl"][owners[0]], "flow", "unrelated"),
        ):
            saved = row[field]
            row[field] = wrong
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "H079"):
                check()
            row[field] = saved

    def test_refresh_checks_the_previous_definition_and_only_its_declared_fields(self):
        key = self.ids[0]
        prior = dict(failure="old", revision="a" * 40)
        self.new["features/F*.jsonl"][key].update(prior)
        latest = deepcopy(self.new)
        row = latest["features/F*.jsonl"][key]
        row.update(failure="new", revision="b" * 40)
        revision = dict(id=key, kind="修订", commit=row["revision"], prior=prior)

        def refresh(**patch):
            return compare(self.new.__getitem__, latest.__getitem__, self.queue, refresh=revision | patch)

        result = refresh()
        self.assertEqual(result["affected"], [key])
        self.assertEqual(result["reasons"], {key: ["feature.failure", "feature.revision"]})
        for change in ({"id": self.ids[1]}, {"prior": prior | {"failure": "wrong"}}, {"commit": "c" * 40}):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "增量|修订历史"):
                refresh(**change)
        for target, field in (
            (row, "flow"),
            (latest["interactions/W*.jsonl"][self.actions[-1]], "result"),
            (latest["mappings/independent.jsonl"][self.ids[-1]], "scope"),
        ):
            saved = target[field]
            target[field] = "unexpected"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "增量"):
                refresh()
            target[field] = saved


if __name__ == "__main__":
    unittest.main()
