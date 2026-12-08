#!/usr/bin/env python3
"""Compare current HTTP contracts with the last deployed compatible API."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BASELINE = "8fda4201ac56313d821bae4da742197e82d7c8ce"
METHODS = {"get", "post", "patch", "put", "delete", "head", "options"}


def resolve(doc, item):
    if "$ref" not in item:
        return item
    obj = doc
    for part in item["$ref"].removeprefix("#/").split("/"):
        obj = obj[part.replace("~1", "/").replace("~0", "~")]
    return obj


def compatible(before, after):
    problems = []

    def check(a, b, side, path, visited):
        a, b = resolve(before, a), resolve(after, b)
        key = id(a), id(b), side
        if key in visited:
            return
        visited = visited | {key}
        if a.get("type") != b.get("type") or a.get("const") != b.get("const"):
            problems.append(path + " type/const changed")
            return
        for field in (
            "enum",
            "format",
            "pattern",
            "minimum",
            "maximum",
            "minLength",
            "maxLength",
            "minItems",
            "maxItems",
            "additionalProperties",
        ):
            x, y = a.get(field), b.get(field)
            if isinstance(x, dict) and isinstance(y, dict):
                check(x, y, side, path + "." + field, visited)
            elif x != y:
                if (
                    field == "enum"
                    and x
                    and y
                    and (set(x) <= set(y) if side == "input" else set(y) <= set(x))
                ):
                    continue
                problems.append(path + " " + field + " changed")
        for union in ("oneOf", "anyOf", "allOf"):
            left, right = a.get(union, []), b.get(union, [])
            if len(left) != len(right):
                problems.append(path + " " + union + " changed")
            else:
                for i, (x, y) in enumerate(zip(left, right)):
                    check(x, y, side, f"{path}.{union}[{i}]", visited)
        old, new = set(a.get("required", [])), set(b.get("required", []))
        if new - old if side == "input" else old - new:
            problems.append(path + " required fields changed")
        for prop, value in a.get("properties", {}).items():
            if prop not in b.get("properties", {}):
                problems.append(path + " missing " + prop)
            else:
                check(value, b["properties"][prop], side, path + "." + prop, visited)
        if "items" in a:
            check(a["items"], b.get("items", {}), side, path + "[]", visited)

    def content(old, new, side, path):
        for mime, entry in old.get("content", {}).items():
            current = new.get("content", {}).get(mime)
            if current is None:
                problems.append(path + " missing " + mime)
            else:
                check(entry.get("schema", {}), current.get("schema", {}), side, path, set())

    for path, methods in before["paths"].items():
        for method, old in methods.items():
            if method not in METHODS:
                continue
            label = method.upper() + " " + path
            new = after["paths"].get(path, {}).get(method)
            if new is None:
                problems.append(label + " missing route")
                continue

            def params(op):
                return {(p["in"], p["name"]): p for p in op.get("parameters", [])}

            original, current = params(old), params(new)
            for k, p in original.items():
                if k not in current:
                    problems.append(label + " missing parameter " + str(k))
                    continue
                if current[k].get("required") and not p.get("required"):
                    problems.append(label + " parameter now required " + str(k))
                check(p.get("schema", {}), current[k].get("schema", {}), "input", label + " " + k[1], set())
            for k, p in current.items():
                # Origin was already mandatory for mutations at the deployed baseline.
                implicit_origin = k == ("header", "Origin") and method not in {"get", "head"}
                if k not in original and p.get("required") and not implicit_origin:
                    problems.append(label + " new required parameter " + str(k))
            body = old.get("requestBody", {})
            incoming = new.get("requestBody", {})
            if incoming.get("required") and not body.get("required"):
                problems.append(label + " body now required")
            content(body, incoming, "input", label + " request")
            for code, reply in old["responses"].items():
                if code not in new["responses"]:
                    problems.append(label + " missing response " + code)
                else:
                    content(reply, new["responses"][code], "output", label + " " + code)
    return sorted(set(problems))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", default=BASELINE)
    args = parser.parse_args()
    path = "docs/api-v2.json"
    old = subprocess.check_output(["git", "show", f"{args.baseline}:{path}"], cwd=ROOT)
    before = json.loads(old)
    after = json.loads((ROOT / path).read_bytes())
    queue = "/api/v2/targets/{target_id}/threads/{thread_id}/queue"
    retired = {queue, queue + "/reorder", queue + "/start", queue + "/{item_id}"}
    retired |= {
        "/api/v2/local-target/connect",
        "/api/v2/local-target/disconnect",
        "/api/v2/local-target/legacy-operations",
        "/api/v2/local-target/legacy-operations/{operation_id}/review",
    }
    for route in retired:
        before["paths"].pop(route, None)
    retired_fields = {
        "SessionView": ("canUseLocal",),
        "EnrollmentPolicy": ("localAvailable",),
        "TargetPreferences": ("hidden", "tags", "tagAssignments"),
    }
    for name, fields in retired_fields.items():
        schema = before["components"]["schemas"].get(name, {})
        for field in fields:
            schema.get("properties", {}).pop(field, None)
            if field in schema.get("required", []):
                schema["required"].remove(field)
    kind = before["components"]["schemas"]["TargetView"]["properties"]["kind"]
    kind.pop("enum", None)
    kind["const"] = "ssh"
    findings = compatible(before, after)
    for name, fields in retired_fields.items():
        properties = after["components"]["schemas"].get(name, {}).get("properties", {})
        findings.extend(
            name + "." + field + " unexpectedly restored" for field in fields if field in properties
        )
    if after["components"]["schemas"]["TargetView"]["properties"]["kind"].get("const") != "ssh":
        findings.append("TargetView.kind must be SSH only")

    findings += [route + " unexpectedly restored" for route in retired & after["paths"].keys()]
    for message in findings:
        print(message, file=sys.stderr)
    if not findings:
        print("Central HTTP contract retains baseline shapes except explicitly retired routes and fields.")
    return int(bool(findings))


if __name__ == "__main__":
    sys.exit(main())
