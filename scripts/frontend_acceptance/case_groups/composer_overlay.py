"""Prompt conflicts, pointer cancellation and existing focus paths with a visible overlay."""

SITES = {
    "mid-input": {
        189: ("before + 1", "conflict(p,name,editor,ops,before,alert,promptLibraries[0],commandWrites)")
    },
    "proof-mid-prompts": {
        195: ("first()", "expired(option)"),
        225: ("panel.isVisible", "suppress(after,finish,panel)"),
        228: ("window.calls", "rearm(p,finish)"),
    },
    "probes-mid-prompts": {
        70: ("commandWrites", "visible(list,panel,chat,choice,input,commandWrites)"),
        82: ("commandWrites", "sent(list,panel,input,text,commandWrites)"),
    },
    "paths/paths-mid-remark": {
        191: ("viewer.isVisible", "status('image',true,fold,viewer,commandWrites)"),
        194: ("aria-expanded", "status('image',false,fold,viewer,commandWrites)"),
        201: ("commandWrites", "escape(viewer,stopPrompt(p),commandWrites)"),
        226: ("第二条", "move(modifier,modifiers,true,promptLibraries[0],commandWrites)"),
        229: ("第二条", "move(modifier,modifiers,false,promptLibraries[0],commandWrites)"),
        257: ("popup.isVisible", "status('prompt',true,fold,popup,commandWrites)"),
        260: ("aria-expanded", "status('prompt',false,fold,popup,commandWrites)"),
        266: ("commandWrites", "escape(popup,stopPrompt(p),commandWrites)"),
        401: ("commandWrites", "escape(viewer,stopPrompt(p),commandWrites)"),
    },
}
CASES = {f"W15-{n:03}" for n in (*range(200, 206), *range(215, 227), 228, 229)} | {
    "W16-240",
    "W16-241",
    "W17-190",
}
