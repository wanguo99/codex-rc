"""The new postconditions must reject extra writes and incomplete observations."""

import shutil
import subprocess
import unittest

import account_recheck as account
import draft_recheck as draft
import prompt_recheck as prompts


class InputTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for the actual injected guards")
    def test_extra_writes(self):
        code = """
        const assert = require('node:assert/strict')
        const check = (_,valid) => assert.ok(valid)
        const same = (a,b) => JSON.stringify(a) === JSON.stringify(b)
        function verify(index,traffic,rest) {
        %s
        traffic.push(...rest)
        %s
        }
        for (const [index,rest] of [[1,['GET','PUT','PUT']],[2,['GET','PUT','GET','GET','PUT']]]) {
          verify(index,['GET'],rest)
          verify(index,['GET','GET'],rest)
          assert.throws(() => verify(index,['GET','PUT'],rest))
          assert.throws(() => verify(index,['GET'],[...rest,'PUT']))
          assert.throws(() => verify(index,['GET'],rest.slice(1)))
        }""" % (prompts.PHASE, prompts.END)
        subprocess.run(["node", "-e", code], check=True)

    def test_both_saves_required(self):
        checks = ["FE3.account.scope"] * 2 + [
            "W15-158.direct",
            "W15-131.recheck",
            "W15-165.followup1",
            "W15-165.followup2",
        ]
        checks += [
            "INT.prompts.complete.1",
            "INT.prompts.complete.2",
            "INT.prompts.startup.1.2",
            "INT.prompts.startup.2.1",
        ]
        self.assertTrue(prompts.assess(dict(case="prompts-current", checks=checks), {}))
        for i in range(len(checks)):
            self.assertFalse(
                prompts.assess(dict(case="prompts-current", checks=checks[:i] + checks[i + 1 :]), {})
            )

    def test_account_message_and_retry(self):
        def ok(labels):
            return account.assess(
                dict(case="registry-invitations", checks=["INT.account." + s for s in labels]), {}
            )

        self.assertTrue(ok(["deadline.approved"] * 2))
        self.assertFalse(ok(["deadline.former"] * 2))
        self.assertFalse(ok(["deadline.network"] * 2))
        self.assertFalse(ok(["network.network"] * 2))
        self.assertTrue(ok(["network.network", "retry"] * 2))

    def test_draft_failure_stays_failed(self):
        row = dict(case="notice-retry", checks=["W15-104.retry", "FE6.draft.retry", "FE3.account.scope"])
        self.assertFalse(draft.assess(row, {}))
        row["checks"].extend(["FE6.draft.clear", "W15-106"])
        self.assertTrue(draft.assess(row, {}))
