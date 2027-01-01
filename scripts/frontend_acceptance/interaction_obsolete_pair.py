"""Expired index and detail reads, two synthetic targets and no responses.

Use --case expired401|expired403|expired404|detail|denied|logout|earlier with
optional --narrow or --rust-binary PATH. Only loopback targets are enrolled.
"""

from interaction_pair import revised
from interaction_targets_pair import Scopes
from receipt_targets_pair import run_targets
from rust_fixture import TURN

CASES = ("expired401", "expired403", "expired404", "detail", "denied", "logout", "earlier")


class Expiring(Scopes):
    def __init__(self, client, hosts, case):
        super().__init__(client, hosts, "reconnect")
        for host in self.hosts:
            host.pending = revised(host.account + " question?")
        if case == "logout":
            self.steps = ("burst",)
        elif case == "earlier":
            self.steps = ("retire", "renew", "late", "revoke")
        else:
            first = "late" if case.startswith("expired") else "burst"
            self.steps = (first, "offline", "rotate", "scan", "verify", "revoke")

    async def stage(self, action):
        if action not in {"scan", "verify", "renew"}:
            await super().stage(action)
            return
        assert self.steps[len(self.done)] == action
        self.done.append(action)
        if action == "renew":
            assert self.alpha.pending is None
            self.alpha.pending = revised("renewed question?")
            await self.alpha.broadcast(self.alpha.pending)
            return
        host = self.alpha if action == "verify" else self.beta
        await host.emit(
            "item/completed",
            turnId=TURN,
            item={"id": action, "type": "agentMessage", "text": "Synthetic change."},
        )

    def verify(self):
        assert all(not h.failed and not h.responses for h in self.hosts)
        super().verify()


if __name__ == "__main__":
    run_targets(Expiring, "interaction_obsolete_pair.mjs", __doc__, CASES)
