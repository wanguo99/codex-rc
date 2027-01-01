"""Explicit many-to-many source line ranges and a gap finder for interactive controls."""

import argparse
from collections import defaultdict
import re
from catalog import index, paths, source
from common import DOC, read, require

VUE = {
    "identity": "AccountProfile EnvironmentConnection EnvironmentEnrollment LogoutPending PasswordChangeForm",
    "session": "AttachmentPreview ComposerInput DeleteCheck ImageViewer InteractionCloseButton InteractionDock InteractionOptions InteractionPanel LifecycleDialog PendingCard SessionRow WorkspaceDialog ComposerStatus DirectoryBrowser InteractionCenter OperationHistoryPanel SessionManagement SessionMenuFrame WorkspaceSessionFilters",
    "live": "ChatItem FlowchartPreview HistorySearchPanel MessageContent MessageSearchPanel MessageTimestamp ModelPermissionsDialog OutputReview QuotaDetailsDialog SessionStatusBar TableReader TurnActivity WorkingIndicator ReplyNavigation SshTerminal TerminalPane WorkspaceTranscript",
}


def owner(path):
    name = path.split("/")[-1].removesuffix(".vue")
    if path.startswith("frontend/src/app/") and name != "ServiceNotice":
        return "identity"
    if path.startswith("frontend/src/workspace/") and name.startswith(("Plan", "Task")):
        return "live"
    return next((k for k, v in VUE.items() if name in v.split()), "shell")


def read_bindings(ids=None):
    result = defaultdict(lambda: defaultdict(set))
    for sheet in sorted((DOC / "bindings").glob("*.psv")):
        for n, line in enumerate(read(sheet).splitlines(), 1):
            data = line.split("|")
            origin = f"{sheet.name}:{n} {line}"
            require(len(data) == 3, origin)
            p, span, group = data
            require(p in paths() and re.fullmatch(r"\d+-\d+", span), origin)
            i, j = map(int, span.split("-"))
            require(1 <= i <= j <= len(source(p)), origin)
            refs = set(group.split(","))
            require(all(re.fullmatch(r"F\d\d-\d{3,}", ref) for ref in refs), origin)
            if ids is not None:
                require(refs <= ids, origin + " 未登记 " + str(refs - ids))
            for ln in range(i, j + 1):
                result[p][ln].update(refs)
    return result


def interactive(p, k):
    return k in {"event", "control", "network"} and p.startswith(
        ("frontend/src/", "frontend/public/", "frontend/index.html")
    )


def gaps(bind, role="", include=False):
    for p, k, i, _, _, name, detail in index("main"):
        if not interactive(p, k) or (role and owner(p) != role):
            continue
        if not include and bind.get(p, {}).get(i):
            continue
        yield p, i, k, name, detail


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("role", choices=[*VUE, "shell", "all"], nargs="?", default="all")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--match", default="")
    ap.add_argument("--verify", action="store_true")
    opts = ap.parse_args()
    ids = {line.split("|")[0] for f in (DOC / "domains").glob("*.psv") for line in read(f).splitlines()}
    counts = defaultdict(list)
    for p, i, k, name, detail in gaps(read_bindings(ids), opts.role if opts.role != "all" else "", opts.all):
        if re.search(opts.match, p):
            counts[p].append(f"{i} {name} {detail[:60]}".strip())
    for p, lines in counts.items():
        print(p, len(lines), "\n" + " / ".join(lines))
    print(sum(map(len, counts.values())), "entries")
    if opts.verify:
        require(not counts, "检查未分配的入口")
