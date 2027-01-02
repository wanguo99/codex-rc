SITES = {
    "refresh-menu-editor": {
        83: ("focused", "neighbor(i,selected,neighbor?grip(editor,neighbor):heading(editor))"),
        136: ("active(row)", "move(common,'down',row,status,await ids(editor),two)"),
        141: ("active(row)", "move(common,'up',row,status,await ids(editor),order)"),
        145: ("active(row)", "move(common,'ArrowDown',row,status,await ids(editor),two)"),
        149: ("active(row)", "move(common,'ArrowUp',row,status,await ids(editor),order)"),
        154: ("swallowed", "context(common,row,swallowed)"),
        157: ("ids(editor)", "move(common,'Shift',row,status,await ids(editor),two)"),
        187: ("ids(editor)", "open(common,mobile,editor,await ids(editor),snapshot)"),
        219: ("personal.settings", "discard(common,mobile,method,menu,editor,entry,personal,defaults,ctx)"),
    }
}

CASES = {
    *(
        f"W07-{n:03}"
        for n in [*range(167, 171), *range(222, 231), *range(234, 237), *range(238, 244), *range(247, 250)]
    ),
}
