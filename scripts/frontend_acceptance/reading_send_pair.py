"""One fixed synthetic message clears a confirmed bookmark in the disposable workbench."""

from delivery_pair import Delivery, FIRST
from single_target import run_single


class PreparedDelivery(Delivery):
    def __init__(self, home):
        super().__init__(home)
        self.text = "\n\n".join(f"Reading fixture paragraph {i}" for i in range(120))

    async def reply(self, ws, method, params):
        result = await super().reply(ws, method, params)
        # Two native turns are available after submission. Each explicit
        # history read must return only items from the requested turn.
        if method == "thread/items/list" and params.get("turnId"):
            result["data"] = [entry for entry in result["data"] if entry["turnId"] == params["turnId"]]
        return result

    def verify(self, mode):
        self.verify_delivery([("turn/start", FIRST)], running=True)
        assert len(self.items) == 1


if __name__ == "__main__":
    run_single(PreparedDelivery, "reading_send_pair.mjs", __doc__)
