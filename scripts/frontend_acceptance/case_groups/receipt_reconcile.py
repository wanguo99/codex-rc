"""Bind reloads to their original caller, batch member and effective access at publication."""

SITES = {
    "operation-reconcile": {
        78: ("v.busyBefore", "inspect(p,v)"),
        166: ("v.changes", "batch(v)"),
        194: ("})", "known(v)"),
        238: ("v.msg", "aborted(p,v)"),
        292: ("v.permissions", "shape(v)"),
    }
}
CASES = {f"W21-{n}" for n in (*range(114, 127), 128, 129, 130, *range(135, 146))}
