"""Select H053/H054 and H101 success paths on both backends. Verify actual synthetic mutations."""

from hashlib import sha256

SOURCES = {
    "upload_receipt_pair": {
        "py": (
            "038f7e7c8a1e50c6be63c35158f63b05366b9f8481080e2573180444f9dbbfc7",
            ('if mode == "python":', 'if mode in ("python", "rust"):'),
        ),
        "mjs": (
            "c3f51e3e89dee514440b61d1f6d89e7160641979b45b0290ee29ce8049c66a61",
            ("const python = mode === 'python'", "const python = ['python','rust'].includes(mode)"),
        ),
    },
    "receipt_batch_pair": {
        "py": (
            "edb08368310270650c48f8e2bc41fdea119c24d4658ce0a3d5bf62ed1a9eae9a",
            ('if mode == "python" else set()', 'if mode in ("python", "rust") else set()'),
        ),
        "mjs": (
            "f663eb8c441296078fabc47c11c89ec468431035d21f20320c79d4f4dd78fec3",
            (
                "if (mode === 'python') await page.evaluate(observe, args)",
                "await page.evaluate(observe, args)",
            ),
            ("if (mode === 'rust') {", "if (!['python','rust'].includes(mode)) {"),
        ),
    },
}

WRITES = {"writes-batch": "receipt_batch_pair"} | {
    "writes-" + variant: "upload_receipt_pair --case " + variant
    for variant in ("button", "enter", "malformed")
}
SERIAL = {"writes-serial-" + variant: WRITES["writes-" + variant] for variant in ("button", "enter")}
WRITES.update(SERIAL)
DELIVERY = "235d5e1440a7a928a69ba2b3f7b8f9a08e51249b98b1e2f7466a5b37ae3970a0"


def select_writes(src, scenarios, group):
    copies = {}
    selected = set(scenarios)
    serial = bool(SERIAL.keys() & selected)
    if serial and selected - SERIAL.keys() - {"clients"}:
        raise ValueError("Keep serial H086 checks in an independent copy")
    for entry in {WRITES[k].split()[0] for k in WRITES.keys() & set(scenarios)}:
        for suffix, (expected, *edits) in SOURCES[entry].items():
            path = src / "scripts/frontend_acceptance" / (entry + "." + suffix)
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != expected:
                raise ValueError("Review new receipt probe")
            text = raw.decode()
            for before, after in edits if group in ("C", "D") else ():
                if text.count(before) != 1:
                    raise ValueError("Changed receipt contract branch")
                text = text.replace(before, after)
            if serial and suffix == "mjs":
                old = "const context = await open(page, activate)"
                if (
                    text.count(old) != 1
                    or sha256((path.parent / "delivery_fixture.mjs").read_bytes()).hexdigest() != DELIVERY
                ):
                    raise ValueError("Review the serial message contract")
                text = text.replace(
                    old,
                    """const context = await open(page, activate, true)
  check('INT.upload.serial', context.control.serialMessages === true && !!context.control.inputVersion,
        '原始 H086 返回已附加、串行消息及输入版本，随后要求 H096 的 followCurrent 为真')""",
                )
            if text != raw.decode():
                copies[path] = text
    for path, text in copies.items():
        path.write_text(text)


def check_writes(case, ids, checks):
    if case not in WRITES:
        return True
    if "FE3.account.scope" not in ids or any(mark.endswith((".blocked", ".gap")) for mark in ids):
        return False
    if case in SERIAL:
        if "INT.upload.serial" not in ids:
            return False
        case = case.replace("-serial-", "-")
    if case == "writes-batch":
        return {f"W21-{n}" for n in (138, 100, 141, 142, 143, 144, 104, 145)} <= set(ids)
    if case == "writes-malformed":
        return {f"W16-{n}" for n in (203, 204, 205, 206, 215)} <= set(ids)
    if case == "writes-enter":
        return "W17-220" in ids
    return any(
        (row["id"], row.get("input")) in {("W17-218", "mouse"), ("W17-219", "touch")} for row in checks
    )
