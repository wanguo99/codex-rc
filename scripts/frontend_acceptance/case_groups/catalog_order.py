"""Each invalid rank receipt must independently restore both saved target views."""

SITES = {
    "refresh-order": {136: (")", "receipt(mode, result)")},
}
CASES = {f"W09-{n}" for n in range(226, 239)}
