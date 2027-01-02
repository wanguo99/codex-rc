"""Use the delivered W19-022 probes with the batch-bound registry observer."""

import pair_024
import plan_018
import replay


def main():
    cli = replay.parser(__doc__)
    cli.add_argument("--groups", choices=("AB", "CD"), required=True)
    args = cli.parse_args()
    args.cases = ["limit-permission", "limit-proposal"]
    if args.groups == "AB":
        args.cases.extend(("scope-preview", "scope-details", "scope-revoke"))
    args.groups = list(args.groups)
    args.engines = ["chromium"]
    args.views = ["touch"]
    return pair_024.run(args, cases=plan_018.CASES, prepare_extra=plan_018.prepare, assess=plan_018.assess)


if __name__ == "__main__":
    raise SystemExit(main())
