"""Assert every receipt label, index scope and manual read trigger independently."""

SITES = {
    "history-review": {
        77: ("reads()", "initial(p,target,only,await reads())"),
        84: ("reads()", "filterBy(state,filter,await reads())"),
        92: ("count", "clear(target,input,refresh,await reads(),count)"),
        96: ("west", "switchTarget(target,input,only,await reads())"),
        115: ("reads()", "invalid(input,s,await reads())"),
        117: ("fill(code)", "typeId(input,lookup,code,await reads())"),
        120: ("operationId", "find('Enter',input,await reads(),code)"),
        124: ("operationId", "find('click',input,await reads(),id)"),
        127: ("reads()", "repeat(await reads(),id,n)"),
        129: ("reads()", "refresh(await reads(),id,n)"),
        133: ("reads()", "list(input,filter,await reads())"),
        190: ("fixture", "label(rows.nth(i),i,names,status)"),
        235: ("alert", "more(rows,more,await reads())"),
        308: ("close.click", "closed('close',await emitted(p))"),
        309: ("Escape", "closed('escape',await emitted(p))"),
        310: ("mouse.click", "closed('outside',await emitted(p))"),
        382: ("核对操作", "waiting(composer,request)"),
    }
}
CASES = {f"W21-{n:03}" for n in (1, 11, 12, 13, *range(15, 21), 22, 23, 24, 28, *range(31, 57), 78, 79, 80)}
