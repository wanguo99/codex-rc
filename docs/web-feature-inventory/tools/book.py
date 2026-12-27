"""Validate the curated rows and join them to the pinned front end and service."""

from collections import Counter, defaultdict
import json
import re

from contracts import DOMAINS, TOOLS, lines, read, require, source, validate_ref
from ledger import ownership
from linkage import detailed_links
from proof import check_ref, status

TEXT_FIELDS = ("id", "name", "screen", "trigger", "when", "access", "result", "otherwise")
LIST_FIELDS = ("sources", "transport", "requires", "examples", "checks")
INPUT_FIELDS = TEXT_FIELDS + LIST_FIELDS
OUTPUT_FIELDS = ("scope", "boundary", "verification")


def records(file):
    return [json.loads(row) for row in file.read_text().splitlines()]


def ranges(ids):
    """Human-readable, lossless runs of consecutive IDs, with both endpoints."""
    out = []
    for key in sorted(set(ids)):
        prefix, seq = key.rsplit("-", 1) if "-" in key else (key[:1], key[1:])
        if out and prefix == out[-1][0] and int(seq) == out[-1][1] + 1:
            out[-1][1] = int(seq)
            out[-1][3] = key
        else:
            out.append([prefix, int(seq), key, key])
    return [a if a == b else a + "–" + b for _, _, a, b in out]


def boundaries():
    notes = {}
    for raw in lines(TOOLS / "boundaries.txt"):
        domain, spec, kind, text = raw.split(" ", 3)
        require(domain in DOMAINS and len(text) > 10, raw)
        for part in spec.split(","):
            a, _, b = part.partition("-")
            require(0 < int(a) <= int(b or a), part)
            for n in range(int(a), int(b or a) + 1):
                key = f"{domain}-{n:03}"
                require(key not in notes, raw)
                notes[key] = (kind, text)
    return notes


def prepared(original, scan, rows, links):
    require(set(scan["catalog"]) and len(rows) > 0, "Empty inventory")
    require(len(scan["catalog"]) == 326, "Unexpected inventory base")
    files = ownership(scan["catalog"])
    sig = set()
    counts = Counter()
    used = defaultdict(set)
    retained = defaultdict(set)
    previous = ""
    out = []
    notes = boundaries()
    for row in rows:
        require(
            set(row) >= set(INPUT_FIELDS) and set(row) <= set(INPUT_FIELDS + OUTPUT_FIELDS), row.get("id")
        )
        e = {k: row[k] for k in INPUT_FIELDS}
        key = e["id"]
        dom = key[:3]
        counts[dom] += 1
        require(dom in DOMAINS and key == f"{dom}-{counts[dom]:03}" and key > previous, ("ID", key, previous))
        previous = key
        for k in TEXT_FIELDS:
            text = e[k]
            require(
                type(text) is str
                and text.strip() == text
                and text
                and "|" not in text
                and "\n" not in text
                and text not in ("-", "待核对", "TODO")
                and "【" not in text,
                (key, k, text),
            )
        identity = e["name"], e["screen"], e["trigger"]
        require(identity not in sig, ("Duplicate entry", key, identity))
        sig.add(identity)
        for k in LIST_FIELDS:
            values = e[k]
            require(
                type(values) is list
                and len(values) == len(set(values))
                and all(isinstance(v, str) for v in values),
                (key, k, values),
            )
        require(e["sources"] and e["checks"], ("Unlinked entry", key))
        for ref in e["sources"]:
            path, start, end = validate_ref(original, ref)
            require(
                path in files and files[path]["kind"] in {"product", "asset", "style", "tool"}, (key, ref)
            )
            require(any(s.strip() for s in source(original / path)[start - 1 : end]), (key, ref))
        for ref in e["checks"]:
            check_ref(original, ref)
        for code in e["transport"] + e["requires"]:
            require(code in links and links[code]["kind"] == "已接入", (key, code))
        for code in e["transport"]:
            used[code].add(key)
        for code in e["examples"]:
            require(code in links and links[code]["kind"] in ("保留适配器", "教程文本"), (key, code))
            retained[code].add(key)
        e["scope"], e["boundary"] = notes.pop(key, ("主线行为", ""))
        out.append(e)
    require(not notes and counts.keys() == DOMAINS.keys(), "Incomplete domains or dangling boundaries")
    require(
        used.keys() == {k for k, v in links.items() if v["kind"] == "已接入"},
        ("Interfaces without entries", set(links) - used.keys()),
    )
    require(retained == {"H037": {"W24-548", "W24-559", "W24-562"}, "H083": {"W10-230"}}, retained)
    return out


def finalized(entries, proof):
    identifiers = {s["source"]: k for k, s in proof["python"].items()}
    links = {}
    for raw in lines(TOOLS / "python-links.txt"):
        key, spec, refs = raw.split(" ")
        require(all(v in identifiers for v in refs.split(",")), raw)
        for group in spec.split(","):
            a, _, b = group.partition("-")
            for n in range(int(a), int(b or a) + 1):
                ident = f"{key}-{n:03}"
                require(ident not in links, ident)
                links[ident] = [identifiers[v] for v in refs.split(",")]
    result = []
    for e in entries:
        verification = status(e, proof)
        verification["python"] = links.pop(e["id"], [])
        result.append({**e, "verification": verification})
    require(not links, sorted(links))
    return result


def reachable(scan):
    catalog = scan["catalog"]
    visited = set()
    stack = ["vite.config.ts"]
    while stack:
        path = stack.pop()
        if path not in visited:
            visited.add(path)
            stack.extend(catalog[path]["imports"])
    extra = {f for f in set(catalog) - visited if f.startswith(("src/", "public/"))}
    require(
        extra
        == {"public/assets/pele-license.txt", "public/assets/xterm-license.txt", "public/icons/icon.svg"},
        ("Unexpected asset or missing dependency", extra),
    )
    return visited


def contract_locations(original, scan):
    path = "docs/api-v2.json"
    spec = read(original / path)
    operations = [item["operationId"] for methods in spec["paths"].values() for item in methods.values()]
    positions = {
        m[1]: n
        for n, text in enumerate(source(original / path), 1)
        if (m := re.match(r'\s*"operationId": "([\w-]+)",?$', text))
    }
    require(len(positions) == len(operations) == 113, "Incomplete operation locations")
    generated = "src/generated-api-v2.ts"
    coordinates = defaultdict(dict)
    for a, b, kind, code in scan["catalog"][generated]["units"]:
        if kind in ("method", "operation"):
            coordinates[code][kind] = "frontend/" + generated + f":{a}-{b}"
    result = {}
    for n, op in enumerate(operations, 1):
        code = f"H{n:03}"
        require(coordinates[code].keys() == {"method", "operation"}, code)
        result[code] = dict(operationId=op, spec=[f"{path}:{positions[op]}"], **coordinates[code])
    return result


def event_locations(original, key, link):
    path = "docs/events-v2.json"
    data = source(original / path)

    def locate(part, lo=1, hi=None):
        lines = [i for i, line in enumerate(data, 1) if i >= lo and i <= (hi or len(data)) and part in line]
        require(len(lines) == 1, (key, part, lines))
        return lines[0]

    def addr(*numbers):
        return [f"{path}:{i}" for i in numbers]

    topic = link["behavior"].split()[0]
    if key == "E00":
        return addr(locate('"x-authentication":'), locate('"x-path":'), locate('"x-subprotocol":'))
    if key == "E09":
        return addr(locate('"x-close":'))
    if key.startswith("E"):
        return addr(locate('"const": "' + topic[1:] + '"'))
    base = locate('"x-ssh-terminal":')
    if key == "T00":
        return addr(locate('"path":', base), locate('"subprotocols":', base))
    if topic[1:] == "binary":
        return addr(locate('"binary":', base))
    return addr(locate('"' + topic[1:] + '":', base))


def api_rows(original, scan, entries, links, proof):
    origins = contract_locations(original, scan)
    table = []
    for code, value in detailed_links(original, scan["catalog"], links).items():
        if code[0] in "TE":
            origins[code] = dict(spec=event_locations(original, code, value))
        for spec in origins.get(code, {}).get("spec", []):
            validate_ref(original, spec)
        referenced = {
            slot: [e["id"] for e in entries if code in e[slot]]
            for slot in ("transport", "requires", "examples")
        }
        ws = code[0] + "00" if code[0] in "ET" else code
        suites = [s for s, v in proof["suites"].items() if ws in v["routes"]]
        py = [k for k, row in proof["python"].items() if code in row["routes"]]
        table.append(
            dict(
                id=code,
                **value,
                contract=origins.get(code),
                direct=referenced["transport"],
                upstream=referenced["requires"],
                examples=referenced["examples"],
                observed=suites,
                pythonTests=py,
            )
        )
    return table
