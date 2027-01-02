SITES = {
    "refresh-menu-sync": {
        131: ("personal.revision", "saved(writes,personal,defaults,order)"),
        201: ("草稿已保留", "blocked(common,local,incoming,editor,await ids(editor))"),
        208: ("alert", "remote(common,incoming,editor,await ids(editor),personal)"),
        239: ("sessionSort", "merged(common,sent,personal,remote,muted,local)"),
        292: ("草稿已保留", "focused(requests,editor,await ids(editor))"),
    },
    "review/review-editor-keys": {
        240: ("state()", "conflict(common,'same',await state(),remote)"),
        243: ("state()", "conflict(common,'changed',await state(),local)"),
        247: ("state()", "conflict(common,'rolledBack',await state(),local)"),
        251: ("focused(entry)", "header(common,menu,entry,writes)"),
        254: ("source", "opened(common,source,await ids(editor),writes)"),
        319: ("writes", "dragged(touch,common,selected,await ids(editor),source,writes,editor)"),
        359: ("personal", "retained(common,methods,await ids(editor),last,personal,prefs())"),
        374: ("alert", "retried(common,methods,writes,field(common),first,last,personal,entry)"),
    },
}

CASES = {
    *(f"W07-{n:03}" for n in [231, 244, 280, 284, 285, 288, 386, 387, *range(392, 400)]),
}
