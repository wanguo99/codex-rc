"""Two unsettled operations with independent automatic checks on real disposable targets.

Run --case distinct|same, optionally --narrow and --rust-binary PATH. Both
targets have the same raw thread ID. The synthetic daemon never starts a turn.
"""

from receipt_targets_pair import IsolatedReceipts, run_targets


class ParallelReceipts(IsolatedReceipts):
    def __init__(self, client, hosts, case):
        super().__init__(client, hosts, case)
        self.order = ("verify",)

    async def stage(self, action):
        assert action == "verify" and not self.steps
        self.verify_calls()
        self.steps.append(action)


if __name__ == "__main__":
    run_targets(ParallelReceipts, "receipt_parallel_pair.mjs", __doc__, ("distinct", "same"))
