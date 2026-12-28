"""Late rename acknowledgement on an isolated, read-only synthetic catalog projection.

The virtual peer stops listing the renamed row; it never archives or deletes
the underlying row. Only the explicit rename itself is a permitted mutation.
"""

from catalog_manage_pair import MenuTarget
from rust_fixture import ACTIVE, SAVED
from single_target import run_single
from task_fixture_pair import READS


class Late(MenuTarget):
    def __init__(self, root):
        super().__init__(root)
        self.withdrawn = False

    async def rpc(self, ws, method, params):
        result = await super().rpc(ws, method, params)
        if method == "thread/list" and self.renamed:
            result["data"] = [entry for entry in result["data"] if entry["id"] != SAVED]
            self.withdrawn = True
        return result

    def verify(self, mode):
        assert self.auth and set(self.paths) == {self.expected_path}
        assert self.loaded == {ACTIVE} and self.saved == {ACTIVE, SAVED}
        assert not self.unexpected and not self.responses and self.pending is None
        assert all(c == "/usr/bin/id -u" for c in self.commands)
        assert all(q["threadId"] == ACTIVE for q in self.calls("thread/resume"))
        assert all(q["currentAccountOnly"] for q in self.calls("thread/list"))
        assert not {f.get("method") for f in self.frames} - READS - {"thread/name/set", "thread/unsubscribe"}
        assert self.renamed == self.withdrawn == (mode == "python")
        assert self.calls("thread/name/set") == (
            [{"threadId": SAVED, "name": "renamed sample"}] if self.renamed else []
        )


if __name__ == "__main__":
    run_single(Late, "receipt_switch_pair.mjs", __doc__)
