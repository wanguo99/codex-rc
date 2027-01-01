"""Synthetic transitions not distinguished by archived single-message assertions."""

SITES = {
    "delivery-scope": {
        58: ("commandWrites.length", "outcomes(workbench)"),
        82: ("commandWrites.length", "identity(workbench)"),
        114: ("operationId", "bounds(workbench)"),
        144: (")", "preflight(workbench)"),
    },
    "composer-history": {308: ("])", "requestKind(p)")},
}
CASES = {f"W17-{n:03}" for n in (40, 41, 42, 55, 60, 62, 64, 66, 67, 69, 81, 120, 121, 135, 136, 224)}
