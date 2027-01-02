"""Split the W15-165 compound assertion without replacing it, for the 024 prompt failure."""

from batch import ROOT, require
import pair_024
import replay
from scripts.build.common import digest, read
from timing_review import change


def instrument(src, scenarios, group):
    require(group in "AB" and scenarios == ["clients", "prompts-current"], "Use only the Python prompt case")
    page = src / "scripts/frontend_acceptance/fe13_prompt_pair.mjs"
    require(
        digest(page) == "7c8fa052b240604b8b17e313be8f2499f9ad7f92af137f8fa9a9c30da6cc8910",
        "Review prompt flow",
    )
    anchor = (
        "      const [fresh] = await Promise.all([response('GET'), activate(button(page, '常用提示词'))])"
    )
    text = change(
        page.read_text(),
        anchor,
        "      const readsBeforeOpen = traffic.filter(m => m === 'GET').length\n" + anchor,
    )
    check = "        check(\n          'W15-165.followup' + index,"
    page.write_text(
        change(
            text,
            check,
            """        check('INT006.order' + index, same(await choices.allTextContents(), items), '有序列表')
        check('INT006.closed' + index, !(await editor.count()), '编辑器退出')
        check('INT006.put' + index, traffic.filter(m => m === 'PUT').length === 2, '两次明确提交')
        check('INT006.before' + readsBeforeOpen, true, '打开管理前的读取次数')
"""
            + check,
        )
    )


if __name__ == "__main__":
    parser = replay.parser(__doc__)
    parser.add_argument("--groups", choices=["A", "B"], nargs="+", default=["A", "B"])
    parser.set_defaults(cases=["prompts-current"], views=["desktop"], engines=["chromium"])
    args = parser.parse_args()
    require(
        read(args.matrix / "versions.json")["batch"]
        == read(ROOT / "docs/acceptance/024/matrix.json")["batch"],
        "Wrong pair",
    )
    raise SystemExit(pair_024.run(args, prepare_extra=instrument))
