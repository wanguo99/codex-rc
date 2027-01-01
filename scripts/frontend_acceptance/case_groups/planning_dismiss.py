SITES = {
    "review/review-plan-dismiss": {
        103: ("launch", "launch(ctx,touch,name)"),
        125: ("inputValue", "spot(ctx,touch,name,target)"),
        155: ("direct", "origin(ctx,touch,name)"),
        166: ("details", "dismissed(ctx,touch,name,anchor)"),
        186: ("aria-expanded", 'kept(ctx,touch,"plan")'),
        191: ("window.copied", 'kept(ctx,touch,"copy")'),
        196: ("focused", 'kept(ctx,touch,"view",view)'),
        200: ("focused", 'kept(ctx,touch,"input",input)'),
        206: ("tabindex", "handle(ctx,handle)"),
        230: ("selected", "selection(ctx,touch,true)"),
        243: ("isCollapsed", "selection(ctx,touch,false)"),
        263: ("session-layers", "modal(ctx,touch,true)"),
        266: ("details", "modal(ctx,touch,false)"),
        283: ("session-menu", "focus(ctx,touch,chat,more(p))"),
        311: ("details", "full(ctx,touch,full,box)"),
        328: ("workspace", "approval(ctx,touch,approval,true)"),
        337: ("workspace", "approval(ctx,touch,approval,false)"),
        376: ("session-layers", "aborted(ctx,touch,request)"),
        381: ("details", "again(ctx,touch)"),
        436: ("tag", "selector(ctx,attr,value)"),
        455: ("hidden", "aside(ctx,true)"),
        459: ("details", "aside(ctx,false)"),
        577: ("上次确认", "history(ctx,plan,reads)"),
        597: ("commandWrites", "restored(ctx,touch,resume,reads)"),
    }
}

CASES = {
    *(f"W19-{n:03}" for n in [3, 7, *range(16, 19), *range(40, 43), *range(701, 756), 759, 767, 768]),
}
