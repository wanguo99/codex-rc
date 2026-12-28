"""Pure terminal labels, scoped observations and read-only connection lifetimes."""

SITES = {"terminal-status": {72: ("])", "scope(p,got)"), 178: ("got.pending", "deadline(got)")}}
CASES = {
    f"W23-{n:03}" for n in (*range(9, 14), 19, 20, 21, 22, 25, 26, 30, 31, *range(36, 40), 195, 196, 329)
}
