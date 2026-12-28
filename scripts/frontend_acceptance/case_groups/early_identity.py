SITES = {
    "identity": {
        14: ("failRead", "watch(page)"),
        22: ("retry.count", "again(method,page,login,retry)"),
        40: ("uncheck", "session(page,pass)"),
        45: ("state.remember", "enter(state,page,workspace)"),
        55: ("cover()", "hidden(page,await cover())"),
        60: ("cover()", "visible(page,await cover(),await checked)"),
    },
    "early-identity": {
        14: ("active(name)", "blank(name,calls,true)"),
        18: ("active(password)", "blank(password,calls,false)"),
        76: ("reads()", "watch(page)"),
        84: ("isDisabled", "locked(page,await stored(page),check,retry)"),
        96: ("isEnabled", "unknown(page,check,retry,writes,reads()-before)"),
        101: ("writes", "current(page,check,retry,writes,reads()-before)"),
        113: ("writes", "logout(t,shell,lock)"),
    },
    "proof-early-identity": {
        62: ("username.inputValue", "fields(username,secret)"),
        72: (")", "revealed(page,secret)"),
        79: ("})", "silent(request)"),
        89: ("page.title", "title(page,true)"),
        114: ("window.hints", "signedOut(page,login,workspace)"),
    },
}

CASES = {
    *(f"W02-{n:03}" for n in [3, *range(5, 10), 12, 15, 18, 29, 30, 40, 41, 43, 45, 46, 50, 52, 53, 55]),
}
