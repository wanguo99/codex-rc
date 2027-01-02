"""Distinguish debounce, in-field matching, native indexes and explicit body-search pages."""

SITES = {
    "proof-early-organization": {
        99: ("seen.filter", "typed(mobile,p,q,seen)"),
        106: ("seen.filter", "submitted(mobile,q,seen)"),
        115: ("inputValue", "clear(mobile,p,q,mode(p))"),
        571: ("outcome.loaded", "filters(p,outcome)"),
    },
    "organize": {
        72: ("搜索会话", "closed(q,button(p,'搜索会话'))"),
        187: ("text(p)", "sorted(value,order,await text(p))"),
        268: ("await look", "match(p,term)"),
        304: (")", "index(calls,q)"),
    },
    "preferences": {97: ("})", "denied(results)")},
    "early-organization": {
        83: ("archived: true", "history(mobile,p,calls)"),
        89: ("继续搜索", "more(mobile,p,calls)"),
        98: ("片段示例", "exit(mobile,p,statusFilter,q,calls)"),
    },
}
CASES = {
    f"W09-{n:03}"
    for n in (10, 12, 19, 20, 22, 24, 25, *range(27, 33), 39, 40, 47, 49, 50, 53, *range(140, 146))
}
