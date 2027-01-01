SITES = {
    "system-pwa-cache": {
        90: ("stored.keys", "install(path,stored,calls)"),
        104: ("!calls.includes", "rejected(invalid(),calls,stored)"),
        121: ("])", "activate(calls)"),
        139: ("mode, method", "bypass(path,calls,await get(path,mode,method))"),
        152: ("stored.keys", "network(path,suffix,stored,calls)"),
        165: ("cached.status", "fallback(path,fail,cached.clone(),stored,calls)"),
        213: ("await get", "asset(path,type,stored,calls,count,hit.clone())"),
        240: ("!stored.has", "invalid(path,result,stored,calls)"),
        322: ("data.apple", "icons(data)"),
    }
}

CASES = {
    *(
        f"W24-{n:03}"
        for n in [
            *range(344, 347),
            350,
            *range(352, 357),
            358,
            359,
            *range(361, 370),
            *range(374, 377),
            *range(379, 385),
            *range(386, 390),
        ]
    ),
}
