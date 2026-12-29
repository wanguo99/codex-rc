"""Label the first unsatisfied clause in selected pinned browser assertions, in a disposable test copy."""

from hashlib import sha256

# Only wrap existing Boolean expressions. Do not call the DOM again, wait again or change an expectation.
CLAUSES = {
    "search": (
        "catalog_search_pair",
        "502801cd39ad3035701b5a9e5fc44118bae0effd022e4c1723eab21da7c82bcc",
        "narrow ? 'W09-020' : 'W09-019',",
        ("query", "maxLength", "early", "late", "rows", "index", "next"),
    ),
    "prompts-current": (
        "fe13_prompt_pair",
        "7c8fa052b240604b8b17e313be8f2499f9ad7f92af137f8fa9a9c30da6cc8910",
        "await panel.locator('.template-remove:enabled').waitFor()\n        return (",
        ("editor", "text", "focus", "enabled", "notice", "choices"),
    ),
    "detached": (
        "fe13_detached_pair",
        "baba8071510471aba3496dd4775312d913501b849d73d0e8cae0281c4f35b3cd",
        "'FE13.detached.W17-086',",
        ("failed", "modal", "send", "row70", "row71", "row72", "quiet"),
    ),
    "coalesced": (
        "interaction_coalesced_pair",
        "5ee94c267292aab9cf913cb5b62a9e3839a44ca8bb2a2a68ad8c4b69bc1853d8",
        "'W18-490',",
        ("fresh", "replay", "closeA", "closeB", "writes"),
    ),
    "history-spec": (
        "fe13_paging_pair",
        "d4edcb7613340c0b7be41692143c4b146f007190b6da1204b4b298ce0433f84b",
        "'W08-120',",
        ("response", "count", "cursor", "newRow", "history", "alert", "extra", "writes"),
    ),
    "uploads": (
        "project_upload_pair",
        "72e1dd657b09e9c8f753349f3186b48eecd0e36ffd5f411675ac0f12aa7755c3",
        "'W16-229',",
        ("removed", "draft", "progress"),
    ),
}


def explain(raw, name):
    _, expected, marker, labels = CLAUSES[name]
    text = raw.decode()
    if sha256(raw).hexdigest() != expected or text.count(marker) != 1:
        raise ValueError("Review changed assertion " + name)
    start = text.index(marker) + len(marker)
    stop = text.index("\n        )" if name == "prompts-current" else ",\n", start)
    fields = text[start:stop].split(" &&" if name == "uploads" else " &&\n")
    if len(fields) != len(labels):
        raise ValueError("Assertion changed " + name)
    wrapped = []
    for expression, tag in zip(fields, labels, strict=True):
        label = f"INT.detail.{name}.{tag}"
        wrapped.append("((v) => { if (!v) check('" + label + "', v, ''); return v })(" + expression + ")")
    return text[:start] + " && ".join(wrapped) + text[stop:]


def instrument(src, cases):
    for case in cases:
        if case == "history-spec":
            continue
        path = src / "scripts/frontend_acceptance" / (CLAUSES[case][0] + ".mjs")
        path.write_text(explain(path.read_bytes(), case))
