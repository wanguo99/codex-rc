"""Internal Docker client. A private stdin pipe tells us when the host task exits."""

from pathlib import Path
import json
import re
import select
import subprocess
import sys
import tempfile


def cancelled():
    return bool(select.select([sys.stdin], [], [], 0)[0])


def remove(identifier):
    # --rm normally wins the race. Retry transient failures for this exact ID only.
    for _ in range(2):
        try:
            result = subprocess.run(
                ["docker", "rm", "--force", identifier],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0 or b"no such container" in result.stderr.lower():
            return
    print("Could not confirm removal of this build container", file=sys.stderr)


def execute(args, cid):
    if cancelled():
        return 130
    created = subprocess.run(["docker", "create", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    if created.returncode:
        return created.returncode
    # Keep the Docker response in memory. The file is informational only.
    identifier = created.stdout.strip()
    if not re.fullmatch(b"[0-9a-f]{64}", identifier):
        raise SystemExit("Docker returned an invalid container ID")
    identifier = identifier.decode("ascii")
    client = status = None
    try:
        if not cancelled():
            with cid.open("x") as stream:
                stream.write(identifier)
            client = subprocess.Popen(["docker", "start", "--attach", identifier], stdin=subprocess.DEVNULL)
            while not cancelled():
                try:
                    status = client.wait(timeout=0.2)
                    break
                except subprocess.TimeoutExpired:
                    pass
        return 130 if status is None else status
    finally:
        if status != 0:
            remove(identifier)
        if client is not None and status is None:
            try:
                client.wait(timeout=2)
            except subprocess.TimeoutExpired:
                client.kill()
                client.wait()


if __name__ == "__main__":
    request = sys.stdin.buffer.readline()
    if not request.endswith(b"\n"):
        raise SystemExit(130)
    with tempfile.TemporaryDirectory(dir=sys.argv[1]) as controller:
        result = execute(json.loads(request), Path(controller) / "id")
    raise SystemExit(128 - result if result < 0 else result)
