"""Management-only overrides for disposable legacy mounts and synthetic v2 responses."""

from pathlib import Path


def setup(src: Path) -> str:
    code = ""
    if (src / "features/account/AccountTicketForm.vue").is_file():
        code += """
        if (["features/account/AccountTicketForm.vue","features/account/RecoverySettings.vue"].includes(path))
          props.port ??= (await import("/src/adapters/v2/account.ts")).accountPort;
        """
    if (src / "features/connections/EnvironmentConnection.vue").is_file():
        code += """
        if (path === "features/connections/EnvironmentConnection.vue")
          props.port ??= (await import("/src/adapters/v2/connections.ts")).connectionPort;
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
        ("features/connections/EnvironmentEnrollment.vue", ENROLL),
        ("features/connections/EnvironmentConnection.vue", RESPONSES),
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


def _status(body: str, target: str, fingerprint="fixture", online=False):
    # Supply an endpoint-specific v2 receipt on the private copy. Do not copy
    # credentials or change any input assertion, tested action or source line.
    return (
        "((b)=>({"
        f"state:'{'online' if online else 'offline'}',targetId:'{target}',"
        f"catalogEmpty:{'true' if online else 'false'},"
        "operationId:b.credential?.operationId,binding:{"
        f"id:'binding',targetId:'{target}',hostFingerprint:'{fingerprint}',"
        "address:b.address,port:b.port,label:b.label,linuxUser:b.linuxUser??b.windowsUser,"
        "socketPath:'/fixture/control.sock',sshPlatform:b.windowsUser?'windows':'linux'"
        "}}))(" + body + ")"
    )


ENROLL = {
    "early-enrollment.test.mjs": [
        ("{ state: 'offline', targetId: 'synthetic' }", _status("r.request().postDataJSON()", "synthetic")),
    ],
    "paths-early-remark.test.mjs": [
        (
            "{ state: 'online', targetId: 'fixture', catalogEmpty: true }",
            _status("req.postDataJSON()", "fixture", online=True),
        ),
    ],
    "enrollment.test.mjs": [
        (
            "{ state: 'offline', targetId: 'fixture-registered' }",
            _status("value", "fixture-registered", "example-fingerprint"),
        ),
        ("id: 'approval-one', ...endpoint", "id: 'approval-one', targetId:null, ...endpoint"),
        ("return json(policy)", "return json({selfService:false,...policy})"),
        (
            "if (path.startsWith('environment-requests/')) data.requests = []",
            "if (path.startsWith('environment-requests/')) {data.requests = [];return json({accepted:true})}",
        ),
        (
            "if (path === 'targets') data.bindings = []",
            "if (path === 'targets') {data.bindings = [];return json({id:'fixture-registered'})}",
        ),
    ],
    "proof-early-enrollment.test.mjs": [
        ("{ state: 'offline', targetId: 'example' }", _status("req.postDataJSON()", "example")),
        ("id: 'p', label: '待办夹具'", "id: 'p',socketPath:'/fixture/control.sock',label:'待办夹具'"),
        (
            "id: 'claimable', label:",
            "id: 'claimable',socketPath:'/fixture/control.sock',targetId:null,label:",
        ),
    ],
}


# The archived fixture used string key versions and returned the connection
# status for every mutation. Provide integer versions and route-specific v2
# receipts, leaving the request recorder untouched.
RESPONSES = {
    "auto-polling.test.mjs": [
        ("'EnvironmentConnection.vue'", "'features/connections/EnvironmentConnection.vue'"),
        ("lastVerifiedAt: 'stamp'", "lastVerifiedAt: 100"),
        ("savedPassword: { id: 'fixture' }", "savedPassword: { revision: 'fixture' }"),
    ],
    "connection-auth.test.mjs": [
        ("revision: 'key-one'", "revision: 1, kind: 'dedicated'"),
    ],
    "proof-early-connections.test.mjs": [
        ("revision: 'dedicated-revision'", "revision: 1, kind: 'dedicated'"),
    ],
    "connection-fixture.mjs": [
        ("revision: 'key-revision'", "revision: 1, kind: body.publicKey ? 'public_only' : 'dedicated'"),
        ("revision: 'candidate-revision'", "revision: 2, kind: 'dedicated', hasPrivateKey: true"),
        (
            "if (!path && method === 'PATCH') target.label = body.label",
            "if (!path && method === 'PATCH') { target.label = body.label; target.configRevision++; return json(target) }",
        ),
        (
            "if (!path && method === 'DELETE') targets.shift()",
            "if (!path && method === 'DELETE') targets.shift(); if (method === 'DELETE') return json({accepted:true}); "
            "if (path === 'connect') return json({...status, operationId:body.operationId})",
        ),
    ],
}
