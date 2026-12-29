"""Read-only delete diagnostics for synthetic busy and archived rows. No delete RPC is permitted."""

from uuid import uuid4

from list_preferences_pair import ARCHIVED, PreferencesTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single

SIDE = [str(uuid4()), str(uuid4())]
CHILD = str(uuid4())


class InspectionTarget(PreferencesTarget):
    def meta(self, thread):
        row = super().meta(thread)
        if thread == ACTIVE:
            row.update(forkedFromId=SAVED)
        if thread == CHILD:
            row.update(
                name="fixture child", parentThreadId=SAVED, status={"type": "active", "activeFlags": []}
            )
        if thread in SIDE:
            row.update(
                name="fixture side " + str(SIDE.index(thread)),
                attachedToThreadId=ARCHIVED,
                forkedFromId=ARCHIVED,
                threadSource="tui_side_chat",
            )
        return row

    async def rpc(self, ws, method, params):
        if method == "thread/list":
            assert params["currentAccountOnly"]
            if "ancestorThreadId" in params:
                child = params["ancestorThreadId"] == SAVED and not params["archived"]
                return {"data": [self.meta(CHILD)] if child else []}
            if "attachedToThreadId" in params:
                sides = params["attachedToThreadId"] == ARCHIVED and params["archived"]
                return {"data": [self.meta(key) for key in SIDE] if sides else []}
        return await super().rpc(ws, method, params)

    def verify(self, mode, *, require_current=False):
        super().verify(mode, require_archive=require_current)
        assert not self.unexpected and all(c == "/usr/bin/id -u" for c in self.commands)
        for key in ("attachedToThreadId", "ancestorThreadId"):
            calls = [p for p in self.calls("thread/list") if key in p]
            if mode == "rust" and not require_current:
                assert not calls
            else:
                for ident in (SAVED, ARCHIVED, *SIDE):
                    assert [p["archived"] for p in calls if p[key] == ident] == [False, True] * (
                        1 if ident == SAVED else 2
                    )


if __name__ == "__main__":
    run_single(InspectionTarget, "catalog_inspection_pair.mjs", __doc__)
