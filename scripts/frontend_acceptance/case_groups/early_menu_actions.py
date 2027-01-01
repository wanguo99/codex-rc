SITES = {
    "refresh-menu-actions": {
        49: ("ids(upper)", "danger(upper,shortcuts)"),
        54: ("window.copies", "copy(mobile,archive,menu,p,threadId)"),
        64: ("linux", "command(mobile,p,linux,false,commandWrites,lifecycleWrites)"),
        76: (
            "unix://",
            "command(mobile,p,'codex resume --remote unix:// shared',true,commandWrites,lifecycleWrites)",
        ),
        98: ("search.isVisible", "search(mobile,archive,menu,search,p,title)"),
        112: ("calls", "details(mobile,archive,menu,details,title,calls)"),
        129: ("dialog.isVisible", "manage(mobile,archive,name,title,dialog,menu,lifecycleWrites,false)"),
        138: ("lifecycleWrites", "manage(mobile,archive,name,title,dialog,menu,lifecycleWrites,true)"),
        177: ("input.isVisible", "keyboard(key,false,menu,input,anchor,false)"),
        179: ("active(anchor)", "keyboard(key,false,menu,input,anchor,true)"),
        186: ("close.isVisible", "keyboard(key,true,menu,close,anchor,false)"),
        188: ("active(anchor)", "keyboard(key,true,menu,close,anchor,true)"),
    }
}

CASES = {
    *(f"W07-{n:03}" for n in [127, *range(136, 166)]),
}
