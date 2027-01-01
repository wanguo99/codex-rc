"""Check the history and review of one unknown message on a disposable target."""

from delivery_pair import Delivery, FIRST
from single_target import run_single


class UnknownReceipt(Delivery):
    async def reply(self, ws, method, params):
        if method == "turn/start":
            # The isolated native target received the call but did not supply a valid turn.
            return {}
        return await super().reply(ws, method, params)

    def verify(self, mode):
        self.verify_delivery([("turn/start", FIRST)], running=False)


if __name__ == "__main__":
    run_single(UnknownReceipt, "receipt_history_pair.mjs", __doc__)
