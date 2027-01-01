from pathlib import Path

early = """    await rows.nth(60).waitFor({state:'attached'})
    const observedRows=await rows.count()
    check('FE12.H109.live',cycle.r.ok()&&cycle.data.nextCursor&&cycle.data.nextCursor!==a&&cycle.data.nextCursor!==b&&observedRows>59&&!(await error.count())&&await earlier.isEnabled(),
      JSON.stringify({rowsBefore:59,rowsAfter:observedRows,newPublicCursor:true,stillEnabled:true,alert:false}))
"""
history = """      if (!start) {
        await tools(panel).nth(60).waitFor({state:'attached'})
        const observedRows=await tools(panel).count()
        check('FE12.H109.history',fail.r.ok()&&fail.data.nextCursor&&fail.data.nextCursor!==firstCursor&&fail.data.nextCursor!==cursor&&observedRows>60&&!(await indicator(panel).count())&&await earlier(panel).isEnabled(),
          JSON.stringify({rowsBefore:60,rowsAfter:observedRows,newPublicCursor:true,stillEnabled:true,alert:false}))
      }
"""


def install(home):
    import shutil

    folder = Path(home) / "scripts/frontend_acceptance"
    for helper in ("fe12_rows_pair.mjs", "fe12_sort_pair.mjs"):
        shutil.copy2(Path(__file__).with_name(helper), folder / helper)
    for which, needle, insert in [
        ("earlier", "    await expectCycle(requireHistory, cycle, a, error)", early),
        (
            "history",
            "      await expectCycle(requireHistory && !start, fail, firstCursor, indicator(panel))",
            history,
        ),
    ]:
        source = folder / f"activity_{which}_pair.mjs"
        body = source.read_text()
        if body.count(needle) != 1:
            raise ValueError("Unexpected activity assertion location")
        name = f"fe12_observe_{which}_pair.mjs"
        (folder / name).write_text(body.replace(needle, insert + needle))
        (folder / f"fe12_cycle_{which}_pair.mjs").write_text(
            "import {activity} from './" + name + "'\nawait activity()\n"
        )
