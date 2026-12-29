"""Independently apply main W08-121 to the FE13 late-page scenario. The R52 job remains separate."""

from hashlib import sha256
import os
from pathlib import Path

from explain import explain

from catalog_paging_pair import PagedTarget
from single_target import run_single


class CatalogRecovery(PagedTarget):
    def verify(self, mode):
        super().verify(mode)
        assert mode in ("rust", "python") and len(self.attempts) == 3


def main():
    folder = Path("scripts/frontend_acceptance")
    raw = (folder / "fe13_paging_pair.mjs").read_bytes()
    if (
        not __debug__
        or sha256(raw).hexdigest() != "d4edcb7613340c0b7be41692143c4b146f007190b6da1204b4b298ce0433f84b"
    ):
        raise SystemExit("Review the new paging scenario against W08-121")
    text = explain(raw, "history-spec") if os.getenv("RC_INT_DETAIL") == "1" else raw.decode()
    begin = text.index("  check(\n    'FE13.R52.notice',")
    end = text.index("  const advance =", begin)
    with (folder / "catalog_spec_pair.mjs").open("x") as output:
        output.write(
            text[:begin]
            + """  check(
    'W08-121.silent',
    (await alert.count()) === 0,
    '按正式定义，续页读取超时不额外显示分页错误提示',
  )
"""
            + text[end:]
        )
    try:
        run_single(CatalogRecovery, "catalog_spec_pair.mjs", __doc__)
    finally:
        (folder / "catalog_spec_pair.mjs").unlink()


if __name__ == "__main__":
    main()
