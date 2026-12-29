"""Add a pre-assertion UI observation beside the original FE11 cycle check."""

import asyncio, json, sys, tempfile
from pathlib import Path
from activity_history_pair import HistoryTarget
from activity_earlier_pair import EarlierTarget
from single_target import run


async def attempt(source, binary):
    kind = EarlierTarget if source == "earlier" else HistoryTarget
    traces = {}

    class Trace(kind):
        require_activity = True

        def activity(self, turn, params):
            result = super().activity(turn, params)
            prior = int(params.get("cursor") or "0")
            after = int(result.get("nextCursor") or "0")
            traces.setdefault(turn, []).append((prior, after))
            return result

    with tempfile.TemporaryDirectory(prefix="fe12-") as wd:
        try:
            await run(Path(wd), binary, False, Trace, "fe12_cycle_" + source + "_pair.mjs")
        finally:
            values = list(traces.values())
            print(json.dumps({"fixtureH109": source, "native": values}), flush=True)
            selected = [v for v in values if v[-1][1] == 30 and any(i == 60 for i, _ in v)]
            assert len(selected) == 1
            calls = selected[0]
            assert calls[0] == (0, 0) and calls[1][0] == 0 and (30, 30) in calls
            assert calls[-1][0] >= 60 and calls[-1][1] == 30
            assert all(calls[i][1] == calls[i + 1][0] for i in range(len(calls) - 1))
            assert [end for _, end in calls if end in (30, 60)] == [30, 30, 60, 30]
            print(json.dumps({"nativeCycle": [30, 60, 30], "verified": True}), flush=True)


if __name__ == "__main__":
    assert sys.argv[1] in ("earlier", "history")
    asyncio.run(attempt(sys.argv[1], Path(sys.argv[2]).resolve(strict=True)))
