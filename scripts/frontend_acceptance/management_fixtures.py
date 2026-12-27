"""Management-only overrides for disposable legacy mounts and synthetic v2 responses."""

from pathlib import Path


def setup(src: Path) -> str:
    code = ""
    if (src / "features/account/AccountTicketForm.vue").is_file():
        code += """
        if (["features/account/AccountTicketForm.vue","features/account/RecoverySettings.vue"].includes(path))
          props.port ??= (await import("/src/adapters/v2/account.ts")).accountPort;
        """
    return code


def adapt(src: Path, path: Path, text: str) -> str:
    if (src / "features/account/AccountTicketForm.vue").is_file():
        text = (
            text.replace("'AccountMenu.vue'", "'features/account/AccountMenu.vue'")
            .replace("'app/AccountTicketForm.vue'", "'features/account/AccountTicketForm.vue'")
            .replace("'app/RecoverySettings.vue'", "'features/account/RecoverySettings.vue'")
        )
    for marker, data in (("features/account/AccountTicketForm.vue", ACCOUNT),):
        if not (src / marker).is_file():
            continue
        for old, new in data.get(path.name, []):
            if text.count(old) != 1:
                raise ValueError(f"Review obsolete management fixture at {path.name}: {old[:30]}")
            text = text.replace(old, new)
    return text


ACCOUNT = {
    "harness.mjs": [
        ("return json({ method, code:", "return json({ method, question, code:"),
        (
            "return json({ code: 'synthetic-register-code' })",
            "return json({ method: 'code', code: 'synthetic-register-code' })",
        ),
    ],
    "proof-early-account.test.mjs": [
        (
            "json: { code: 'synthetic-register-code' }",
            "json: { method: 'code', code: 'synthetic-register-code' }",
        ),
    ],
}
