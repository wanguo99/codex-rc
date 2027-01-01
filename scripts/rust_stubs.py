"""Compare the isolated Rust application with the stock HTTP contract, including unfinished work."""

from collections import Counter
import json
from pathlib import Path
import re
import ssl
import subprocess
from uuid import uuid4

import httpx

from rust_contract import routes

ROOT = Path(__file__).resolve().parents[1]


def key(method, path):
    return method.upper(), re.sub(r"{[^}]+}", "{}", path)


def inventory(executable, url, root, *, verify_missing_order=False):
    """Probe only the disposable server before authenticating. No production URL option."""
    contract = json.loads((ROOT / "docs/api-v2.json").read_text())["paths"]
    expected = {
        key(method, path): path
        for path, operations in contract.items()
        for method in operations
        if method in {"get", "put", "post", "delete", "patch", "head", "options"}
    }
    extensions = {key("POST", "/api/v2/enroll-macos-ssh")}
    assert {key(m, p) for p, _, verbs, _, _ in routes() for m in verbs} == expected.keys() | extensions
    info = json.loads(subprocess.check_output([executable, "--list-stubs"], timeout=10))
    entries = info["routes"]
    marked = {key(row["method"], row["path"]) for row in entries}
    assert info["apiVersion"] == 2 and len(marked) == len(entries)
    assert not (marked - expected.keys()), marked - expected.keys()
    partial = {key(row["method"], row["path"]) for row in info["partial"]}
    assert partial <= expected.keys() - marked and len(partial) == len(info["partial"])
    for row in info["partial"]:
        assert row["missing"] and len(row["missing"]) == len(set(row["missing"]))
    # Every archived variant advertised by the stock API must be considered
    # explicitly. Never serve non-archived data for an archived request.
    archived = {
        key(method, path)
        for path, operations in contract.items()
        for method, op in operations.items()
        if any(p["name"] == "archived" for p in op.get("parameters", []))
    }
    unimplemented = {
        key(row["method"], row["path"]) for row in info["partial"] if "archived" in row["missing"]
    }
    assert archived - marked == unimplemented
    order = key("PATCH", "/api/v2/session-order")
    if verify_missing_order:
        assert order in expected and order not in marked | partial
    public = {"deployment", "auth/session", "health/ready", "health/live"}
    tls = ssl.create_default_context(cafile=str(root / "tls.crt"))
    with httpx.Client(base_url=url, verify=tls, trust_env=False, headers={"Origin": url}) as anonymous:
        for (method, normalized), path in expected.items():
            sample = re.sub(r"{[^}]+}", str(uuid4()), path)
            response = anonymous.request(method, sample, json={} if method != "GET" else None)
            if verify_missing_order and (method, normalized) == order:
                assert response.status_code == 405
                assert not response.content
                assert "location" not in response.headers and "set-cookie" not in response.headers
            elif method == "GET" and path.removeprefix("/api/v2/") in public:
                assert response.status_code == 200
            elif method == "POST" and path == "/api/v2/auth/login":
                assert response.status_code == 422
            else:
                assert response.status_code == 401, (method, normalized, response.status_code)
        assert anonymous.get("/api/v2/no-such-endpoint").status_code == 404
        assert anonymous.post("/api/v2/health/live").status_code == 405
    if verify_missing_order:
        print("BLOCKED: H114 PATCH /session-order remains unregistered (405)")
    print(
        f"PASS: {len(expected) - int(verify_missing_order)} stock v2 methods routed, {len(marked)} pending, {len(partial)} partial"
    )
    return entries


def assert_refused(response):
    assert response.status_code == 422, (response.request.method, response.status_code)
    assert response.headers["x-rc-stub"] == "true"
    body = response.json()
    assert body["code"] == "NOT_IMPLEMENTED" and body["phase"] == "before_dispatch"
    assert body["nextAction"] == "correct" and "operationId" not in body and "state" not in body


async def exercise_stubs(client, entries, host, target, thread, epoch):
    session = (await client.get("auth/session")).json()
    values = {"target": target, "id": thread, "workspace_id": session["workspace"]["id"]}
    before = (await client.get(f"targets/{target}/operations")).json()
    start, answers = len(host.frames), len(host.responses)
    outcomes = Counter()
    for entry in entries:
        method, pattern, reply = entry["method"], entry["path"], entry["reply"]
        path = re.sub(r"{([^}]+)}", lambda m: values.get(m[1], str(uuid4())), pattern).removeprefix(
            "/api/v2/"
        )
        body = {"operationId": str(uuid4()), "connectionEpoch": epoch} if method != "GET" else None
        if reply == "search":
            body = {"query": "synthetic", "archived": False}
        response = await client.request(method, path, json=body)
        assert response.headers.get("x-rc-stub") == "true", (method, pattern, response.status_code)
        if reply == "refuse":
            assert_refused(response)
        else:
            # The client's response hook also validates the stock Pydantic model.
            assert method == "GET" or (method == "POST" and reply == "search")
            assert response.status_code == 200, (method, pattern, response.status_code)
            data = response.json()
            if reply in ("limits", "models", "usage"):
                assert data["available"] is False
            if reply == "search":
                assert data["limitReached"] and data["matches"] == [] and data["scanned"] == 0
            if reply == "delete_check":
                assert data["activeReferenceCount"] is None and data["reason"] == "unverifiable"
            if "epoch" in data:
                assert data["epoch"] == epoch and data["targetId"] == target
        outcomes[response.status_code] += 1

    base = f"targets/{target}"
    selected = f"{base}/threads/{thread}"
    for path in (
        base + "/threads",
        selected + "/transcript",
        selected + "/details",
        selected + "/message-time",
    ):
        assert_refused(await client.get(path + "?archived=true"))
    scope = (await client.get(base + "/preferences")).json()["scope"]
    assert scope
    query = {"epoch": epoch, "scope": scope}
    reading = selected + "/reading"
    original = await client.get(reading, params=query)
    assert original.status_code == 200
    archived = dict(query, archived=True)
    assert_refused(await client.get(reading, params=archived))
    assert_refused(await client.patch(reading, params=archived, json=original.json()))
    assert (await client.get(reading, params=query)).json() == original.json()
    assert (await client.get(reading, params=dict(archived, scope="wrong"))).status_code == 409
    for unsupported in (
        {"method": "dedicated", "revision": 1},
        {"method": "candidate", "revision": 2, "candidateId": str(uuid4())},
    ):
        payload = dict(operationId=str(uuid4()), **unsupported)
        assert_refused(await client.post(base + "/connect", json=payload))
        assert (await client.post(f"targets/{uuid4()}/connect", json=payload)).status_code == 404
    for unsupported in ({"images": ["fixture"]}, {"files": [{}]}, {"followCurrent": True}):
        payload = dict(
            operationId=str(uuid4()),
            connectionEpoch=epoch,
            expectedTurnId=None,
            text="fixture",
            **unsupported,
        )
        assert_refused(await client.post(selected + "/messages", json=payload))
    assert_refused(
        await client.post(
            selected + "/interactions/example/responses",
            json=dict(operationId=str(uuid4()), connectionEpoch=epoch, contextVersion="0" * 64, dismiss=True),
        )
    )
    assert (await client.get(f"targets/{target}/operations")).json() == before
    assert len(host.responses) == answers
    for frame in host.frames[start:]:
        assert frame.get("method") in {"account/read", "thread/list", "thread/loaded/list", "thread/read"}
    assert (await client.get(base + "/models?epoch=stale")).status_code == 409
    assert (await client.get(base + "/limits", headers={"X-RC-Device": "wrong"})).status_code == 401
    assert (await client.get(f"targets/{uuid4()}/limits")).status_code == 404
    assert (await client.get(f"workspaces/{uuid4()}/members")).status_code == 404
    assert (await client.post(base + "/batch", headers={"Origin": "https://invalid.test"})).status_code == 403
    assert (
        await client.post(base + f"/threads/{uuid4()}/history-search", json={"query": "x"})
    ).status_code == 404
    print(
        f"PASS: {outcomes[200]} typed empty/unavailable responses, {outcomes[422]} explicit refusals, no dispatch"
    )
