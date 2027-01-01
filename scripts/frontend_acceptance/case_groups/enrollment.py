"""Check each enrollment case only on its own inputs and postconditions."""

SITES = {
    "enrollment": {
        69: ("fixture-only", "watchClaim(panel)"),
        71: ("添加已核准连接", "approved(panel, writes, approval.id)"),
        103: ("await inputs()", "watchClaim(panel)"),
        110: ("approvalId", "accepted(panel, writes, endpoint, original)"),
        120: ("添加已核准连接", "directPolicy(panel, writes)"),
        157: ("label.inputValue()", "automaticLabel(label, endpoint)"),
        164: ("remember.check()", "credentialSet(form, input, port, password, remember)"),
        168: ("label.inputValue()", "changedEndpoint(form, input, port, password, remember, label)"),
        178: ("form.waitFor", "escapeForm(add, form, inputs, password, remember, writes)"),
        203: ("pass.inputValue()", "platform(form, type, pass)"),
        210: ("windowsUser", "windows(via, writes, endpoint)"),
        254: ("private_key", "linux(writes, endpoint)"),
        273: ("信任并连接", "hostCycle(prompt, cancel, false)"),
        275: ("active(cancel)", "hostCycle(prompt, cancel, true)"),
        280: ("ssh-host-check", "cancelledHost(detected, prompt, form, writes)"),
        289: ("confirmationId", "trustedLinux(writes, endpoint, form)"),
        313: ("windows", "selectedPlatform(system, trust, writes, 'windows')"),
        316: ("trust.isEnabled()", "selectedPlatform(system, trust, writes, 'linux')"),
    },
    "proof-early-enrollment": {
        160: ("body, endpoint", "endpointProof(address, label, body, endpoint, credential, key)"),
        201: ("phrase.inputValue()", "privateCleared(input, address, port, key, phrase, sent)"),
    },
    "early-enrollment": {
        147: ("ssh-host-check", "cancelledTouch(how, form, pass, prompt, writes)"),
        181: ("isDisabled()", "checkingHost(form, close)"),
        193: ("确认 SSH 主机", "checkIgnored(p, form, how)"),
        226: ("login.waitFor()", "expiredPolicy(p, login, reads)"),
    },
    "paths/paths-early-devices": {
        77: ("posts[i]", "detectedHost(confirm, posts, i, endpoint)"),
        137: ("isChecked()", "openEmpty(form, method)"),
        141: ("posts, []", "closedTouch(form, how, posts)"),
    },
    "auto-timeouts": {
        214: ("row.isVisible()", "policyRefused(p, alert, row, add)"),
    },
}
CASES = {
    f"W05-{n:03}"
    for n in [
        5,
        9,
        11,
        13,
        *range(16, 19),
        22,
        24,
        34,
        39,
        40,
        *range(45, 48),
        55,
        56,
        *range(58, 61),
        *range(63, 67),
        69,
        76,
        92,
        93,
        *range(95, 102),
    ]
}
