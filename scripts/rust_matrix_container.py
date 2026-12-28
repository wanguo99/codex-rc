"""Return template-only contract observations from the isolated test runner."""

from contextlib import contextmanager
import json
from pathlib import Path
from unittest.mock import patch


# The endpoint containers never receive this mount. Only the disposable
# comparison container sees the scratch file, and only during matrix capture.
SINK = Path("/app/checked.jsonl")
receiver = None


@contextmanager
def mount(base, metadata):
    if receiver is None:
        yield
        return
    output = base / "checked.jsonl"
    output.touch(mode=0o600, exist_ok=False)
    metadata.extend(["-v", f"{output}:{SINK}:rw"])
    yield
    with output.open() as records:
        for line in records:
            receiver(*json.loads(line))


@contextmanager
def service(rust):
    if not SINK.is_file():
        yield
        return
    import rust_contract

    samples = set()
    validate = rust_contract.validate

    def observe(response):
        result = validate(response)
        method = response.request.method
        if (
            response.is_success
            and response.request.url.host == "127.0.0.1"
            and response.headers.get("x-rc-stub") != "true"
        ):
            for path, pattern, methods, expected, _ in rust_contract.routes():
                if method in methods and pattern.fullmatch(response.request.url.path):
                    if (method, path) in rust_contract.checked and response.status_code == expected:
                        samples.add(("rust" if rust else "python", method + " " + path, response.status_code))
                    break
        return result

    with patch.object(rust_contract, "validate", observe):
        yield
    if rust_contract.issues:
        raise AssertionError("Container route contract failure")
    with SINK.open("a") as stream:
        for sample in sorted(samples):
            print(json.dumps(sample), file=stream)
