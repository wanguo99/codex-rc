"""Create, name, restore and close via real dialogs and continue from the selected workspace."""

SITES = {
    "proof-early-lifecycle": {
        34: (")", "create(ctx,picker(p),target(p),chooseModel(p))"),
        52: ("lifecycleWrites", "names(ctx,directory,picker,create)"),
    },
    "lifecycle": {
        85: ("active(name)", "cycle(name,close,true)"),
        87: ("active(close)", "cycle(name,close,false)"),
        194: ("active(close)", "tab(menu,close)"),
        212: ("active(opener)", "escape(mobile,opener,menu)"),
        274: ("改名后", "draft(p,d,input,lifecycleWrites)"),
    },
    "paths/paths-early-navigation": {
        123: ("aria-expanded", "expand(key,fold,await visible(),lifecycleWrites)")
    },
    "lifecycle-checks": {364: ("lifecycleWrites", "restore(p,statusFilter,menu,d,lifecycleWrites)")},
    "organize": {229: ("}", "batch(p,sessionRow('归档样例'),statusFilter)")},
    "auto-gestures": {
        221: ("style()", "scroll(await style(),dialog,await emitted(p))"),
        228: ("emitted(p)", "lost(await style(),dialog,await emitted(p))"),
    },
    "paths/paths-late-selection": {
        48: ("batchId", "batchId(p,panel,batchId,posts)"),
        52: ("posts.length", "itemId(p,panel,single,posts)"),
        86: ("posts.length", "resumeId(selection,posts)"),
    },
}
CASES = {
    f"W10-{n:03}" for n in (1, 7, 8, 9, 33, 34, 55, 56, 59, 84, 85, 86, 133, 151, 231, 232, 277, 278, 279)
}
