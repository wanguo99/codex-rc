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
    for marker, data in (
        ("features/account/AccountTicketForm.vue", ACCOUNT),
        ("features/administration/AdministrationView.vue", ADMIN),
    ):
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


ADMIN = {
    "admin.test.mjs": [
        (
            "if (path === 'users/generated') return json({ initialPassword:",
            "if (path === 'users') return json(user(value.username, value.platformRole)); "
            "if (path.startsWith('users/') && !path.endsWith('/temporary-password') && path !== 'users/generated') { "
            "const item = items.find(u => u.id === path.split('/')[1]); return json({...item,...value,"
            "...(path.endsWith('/offboard') ? {enabled:false,departed:true}: {})}) } "
            "if (path === 'users/generated') return json({ user:user(value.username, value.platformRole), initialPassword:",
        ),
    ],
    "early-admin.test.mjs": [
        (
            "return r.fulfill({ json: { accepted: true } })",
            "return r.fulfill({json:account(writes.at(-1).username,{platformRole:writes.at(-1).platformRole})})",
        ),
    ],
    "proof-early-admin.test.mjs": [
        (
            "? { initialPassword: 'synthetic-once' }",
            "? { user:user(data.username,true,data.platformRole), initialPassword: 'synthetic-once' }",
        ),
        (
            "? { code: 'synthetic-invitation',",
            "? {id:'issued',username:data.username,purpose:data.purpose,code:'synthetic-invitation-for-replay-only',",
        ),
        (
            ": { accepted: true }",
            ": path === 'users' ? user(data.username,true,data.platformRole) : { accepted: true }",
        ),
    ],
    "paths-early-account.test.mjs": [
        (
            "? { initialPassword: 'synthetic-one-time' }",
            "? { user: { id:'created',username:req.postDataJSON().username,enabled:true,platformRole:req.postDataJSON().platformRole },initialPassword:'synthetic-one-time' }",
        ),
        (
            "{ code: 'fixture-only', username: 'fixture-invited'",
            "{ id:'issued',purpose:'invite',code:'fixture-only-invite-for-legacy-tests',username:'fixture-invited'",
        ),
    ],
}
