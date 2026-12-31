"""INT-032. Keep the two-item activation, then check the clicked control inside the original write gate."""

import sys

from batch import require
from catalog_recheck import batch_details, install, locked
import catalog_touch
from goal_flows import replace_once
import replay

# Role and action still have to match. The other instance, visibility,
# checked-row, pending and lock assertions are sampled in the same DOM turn.
INSTANCE = """
async function checkHeld(page, restore) {
  const name = restore ? /^确认恢复归档 [0-9]+ 项$/ : /^确认归档 [0-9]+ 项$/
  const held = page.getByRole('button', { name })
  if (!(await held.isDisabled())) return false
  return held.evaluate((button, action) => {
    const sample = window.readBatchSamples(true).final
    return button === document.querySelector('select[aria-label="批量操作"]')?.nextElementSibling &&
      sample.same && sample.connected && sample.visible && !sample.excluded && !sample.labelOverride &&
      sample.action === action && sample.busy && sample.disabled && sample.count === sample.checked &&
      sample.pending === 2 && !sample.confirmed
  }, restore ? 'unarchive' : 'archive')
}
"""


def bind_instance(src, scenarios, group):
    install(src, scenarios, group)
    js = src / "scripts/frontend_acceptance" / catalog_touch.PROBE
    source = replace_once(js.read_text(), "await confirm.isDisabled()", "await checkHeld(page, restore)")
    js.write_text(source + INSTANCE)


def validate(stage):
    sample = stage["heldState"]
    return (
        locked(sample)
        and not sample["labelOverride"]
        and sample["action"] == stage["action"]
        and sample["count"] == sample["checked"]
        and sample["pending"] == 2
        and sample["confirmed"] == 0
        and stage["counts"][0] == 2
    )


def run(args):
    require(set(args.groups) <= {"B", "D"}, "Use the new Web")
    args.cases, args.views = ["catalog-round"], ["touch"]

    def assess(row, _):
        if row["case"] == "clients":
            return True
        data = batch_details(args.output / "private", tuple(row[k] for k in replay.FIELDS), True)
        return row["checks"] == catalog_touch.DONE and all(validate(stage) for stage in data["stages"])

    return replay.run(args, prepare_extra=bind_instance, assess=assess)


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument(
        "--engines", choices=replay.paired.ENGINES, nargs="+", default=["chromium", "firefox"]
    )
    parser.add_argument("--groups", choices=("B", "D"), nargs="+", default=["D"])
    sys.exit(run(parser.parse_args()))
