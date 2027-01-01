"""Check each interaction_responsive case only on its own inputs and postconditions."""

SITES = {
    "paths/paths-late-selection": {
        179: ("33%", "single(p,region,false,false,interactionWrites)"),
        182: ("50%", "single(p,region,true,false,interactionWrites)"),
        185: ("33%", "single(p,region,false,true,interactionWrites)"),
    },
    "proof-late-inline": {
        65: ("window.toggles", "multiple(p,list,cards)"),
        87: ("window.scrollY", "independent(p,list,top)"),
    },
    "decisions-entry": {
        335: ("request-origin", "captions(p,cards)"),
        340: ("request-heading", "compressed(first)"),
        346: ("request-heading", "taller(p,first,tick)"),
        358: ("focus", "fallback(focus)"),
    },
    "late-cards": {
        84: ("subtitle", "hoverTitle(subtitle,false)"),
        87: ("origin", "hoverSource(origin,false)"),
        93: ("waiting", "deferred(p,waiting)"),
        97: ("subtitle", "hoverTitle(subtitle,true)"),
        99: ("origin.isHidden", "duplicate(origin,subtitle)"),
        105: ("inline", "hoverSource(inline,true)"),
    },
    "responsive": {
        50: ("basis()", "narrow(p,basis)"),
        52: ("basis()", "wide(p,basis)"),
        60: (")", "hints(p,touch,hints)"),
        63: ("fontSize", "font(p,read,true)"),
        67: ("hints()", "low(p,hints)"),
        72: ("composer-status", "folded(p,read,true)"),
        74: ("composer-status", "folded(p,read,false)"),
        77: ("fontSize", "font(p,read,false)"),
    },
}
CASES = {f"W18-{n:03}" for n in [*range(833, 851), *range(865, 872)]}
