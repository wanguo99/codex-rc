"""P3-03. Native input order, EXIF correction and bounded live image reads."""

import argparse
import asyncio
from base64 import b64decode, b64encode
from io import BytesIO
from pathlib import Path
from random import Random
import secrets
import tempfile
from time import monotonic

from PIL import Image

from rust_cli import free_port
from rust_contract import finish
from rust_diff import check, private_environment, start_python, start_rust
from rust_fixture import ENROLL, eventually, login, success
from test_rust_accounts import rotate
from test_rust_admission import Target
from test_rust_intent import conflict, hidden
from test_rust_p3_writes import Project


def oriented(kind):
    source = Image.new("RGB", (2048, 256), "blue")
    source.paste("red", (0, 0, 1024, 256))
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "fixture private label"
    buf = BytesIO()
    source.save(buf, format=kind, exif=exif)
    raw = buf.getvalue()
    if kind == "webp":
        key = raw.index(b"EXIF")
        if not raw[key + 8 :].startswith(b"Exif\0\0"):
            size = int.from_bytes(raw[key + 4 : key + 8], "little") + 6
            raw = raw[: key + 4] + size.to_bytes(4, "little") + b"Exif\0\0" + raw[key + 8 :]
            raw = raw[:4] + (len(raw) - 8).to_bytes(4, "little") + raw[8:]
    return f"data:image/{kind};base64," + b64encode(raw).decode()


def rotated(value, preview=False):
    prefix = "data:image/jpeg;base64,"
    check(value.startswith(prefix), "exact JPEG")
    raw = b64decode(value[len(prefix) :], validate=True)
    check(len(raw) <= (200_000 if preview else 1_000_000), "JPEG size")
    with Image.open(BytesIO(raw), formats=("JPEG",)) as image:
        width, height = image.size
        check(not image.getexif() and b"fixture private label" not in raw, "source metadata escaped")
        check(image.size == ((128, 1024) if preview else (256, 2048)), ("orientation or scale", image.size))
        check(image.getpixel((width // 2, height // 4))[0] > 210, "red top missing")
        check(image.getpixel((width // 2, 3 * height // 4))[2] > 210, "blue bottom missing")


def oversized_after_encoding():
    source = Image.frombytes("1", (2000, 2000), Random(17).randbytes(500_000))
    buf = BytesIO()
    source.save(buf, format="PNG")
    check(len(buf.getvalue()) < 1_000_000, "input must fit")
    final = BytesIO()
    source.convert("RGB").save(final, format="JPEG", quality=50, optimize=True)
    check(len(final.getvalue()) > 1_000_000, "output must not fit")
    return "data:image/png;base64," + b64encode(buf.getvalue()).decode()


class Media(Project):
    async def rpc(self, ws, method, params):
        if method != "thread/items/read":
            return await super().rpc(ws, method, params)
        check(
            params
            == dict(
                threadId=self.threads[3], turnId=self.current[self.threads[3]], itemIds=[params["itemIds"][0]]
            ),
            "exact item query",
        )
        self.times.append(monotonic())
        if self.detail_mode == "empty" or (self.detail_mode == "lag" and len(self.times) < 3):
            return {"data": []}
        content = [
            dict(type="localImage", path="hidden"),
            dict(type="image", url=self.samples[0]),
            dict(type="image", url="https://invalid.invalid"),
            dict(type="image", url=self.samples[2]),
        ]
        content.extend([dict(type="image", url="broken")] * 7 + [dict(type="image", url=self.samples[1])])
        turn = "other" if self.detail_mode == "wrong" else params["turnId"]
        return {"data": [dict(turnId=turn, item=dict(type="userMessage", id="photo", content=content))]}


async def media(t, peer):
    h = t.host
    check(success(await t.resume(3, t.body()))["state"] == "confirmed", "media attach")
    files = [dict(name=" 名 ", content=" line 1\n\t😀\n"), dict(name="b.txt", content="second\r\n")]
    for bad in (
        dict(text=" ", files=files),
        dict(text="body", files=[dict(files[0], name="../bad")]),
        dict(text="body", files=[dict(files[0], content="x\0")]),
    ):
        check(
            (await t.message(3, t.body(expectedTurnId=None, **bad))).status_code == 422, "invalid attachment"
        )
    body = t.body(text="oversized output", expectedTurnId=None, images=[oversized_after_encoding()])
    mixed = dict(body, files=files, operationId=t.body()["operationId"])
    failure = success(await t.client.post(t.thread(3) + "/messages", json=mixed, timeout=40))
    check(failure["state"] == "rejected" and not h.writes(3), "partial mixed dispatch")
    result = success(await t.client.post(t.thread(3) + "/messages", json=body, timeout=40))
    check(result["state"] == "rejected" and not h.writes(3), "over-budget JPEG sent")
    h.samples = [oriented(kind) for kind in ("jpeg", "png", "webp")]
    before = set(h.file_root.rglob("*"))
    body = t.body(text="media", expectedTurnId=None, files=files, images=h.samples)
    reply = success(await t.message(3, body))
    check(reply["state"] == "confirmed", "oriented media")
    check(success(await peer.post(t.thread(3) + "/messages", json=body)) == reply, "peer duplicate")
    conflict(await t.message(3, dict(body, files=files[::-1])))
    [(method, wire)] = h.writes(3)
    expected = [dict(type="text", text="media")] + [
        dict(type="text", text="文件附件 " + f["name"].strip() + "\n" + f["content"]) for f in files
    ]
    check(
        method == "turn/start" and wire["input"][:3] == expected and len(wire["input"]) == 6,
        "file order and whitespace",
    )
    check(set(h.file_root.rglob("*")) == before, "attachment wrote project files")
    for part in wire["input"][3:]:
        rotated(part["url"])
    await media_history(t)
    check(success(await t.resume(0, t.body()))["state"] == "confirmed", "prepare image-only thread")
    for method in ("turn/start", "turn/steer"):
        image = t.body(text=" ", expectedTurnId=h.current.get(h.threads[0]), images=h.pictures[:1])
        check(success(await t.message(0, image))["state"] == "confirmed", "image-only send")
        sent, params = h.writes(0)[-1]
        check(sent == method and [v["type"] for v in params["input"]] == ["image"], "unexpected placeholder")


async def media_history(t):
    h = t.host
    ident = h.threads[3]
    turn = h.current[ident]
    await h.emit("turn/started", threadId=ident, turn=dict(id=turn, status="inProgress", items=[]))
    for key, part in [
        ("photo", dict(type="image", url=h.samples[0])),
        ("plain", dict(type="text", text="[image]")),
    ]:
        await h.emit(
            "item/completed",
            threadId=ident,
            turnId=turn,
            item=dict(type="userMessage", id=key, content=[part], startedAtMs=1900000000000),
        )

    async def applied():
        row = success(await t.client.get(t.thread(3) + "/control"))["thread"]
        return row.get("lastInputAt") == 1900000000

    await eventually(applied)

    async def read(mode, key="photo", images=True):
        h.times = []
        h.detail_mode = mode
        return await t.client.get(t.thread(3) + "/items/" + key, params=dict(turnId=turn, images=images))

    for mode, key, images, calls in [
        ("empty", "unknown", True, 1),
        ("empty", "plain", True, 1),
        ("empty", "photo", False, 1),
        ("wrong", "photo", True, 1),
        ("empty", "photo", True, 3),
    ]:
        hidden(await read(mode, key, images))
        check(len(h.times) == calls, ("bounded missing image reads", mode, key, images, len(h.times)))
    data = success(await read("lag"))
    a, b, c = h.times
    check(b - a >= 0.14 and c - b >= 0.39, "no early retries")
    slots = data["images"]
    check(len(slots) == 10 and slots[1] is None and slots[3:] == [None] * 7, "missing slots and truncation")
    rotated(slots[0], True)
    rotated(slots[2], True)
    check(len(h.writes(3)) == 1, "image reads dispatched a turn")


async def run(root, binary, dist):
    port = free_port()
    url = f"https://127.0.0.1:{port}"
    async with Media(root).listen() as host:
        server = start_rust(root, port, binary) if binary else start_python(root, port, dist)
        with server as (initial, cert, _):
            async with login(url, cert.parent, initial) as actor:
                secret = secrets.token_urlsafe(24)
                await rotate(actor, initial, secret)
                async with login(url, cert.parent, secret) as peer:
                    link = success(await actor.post(ENROLL, json=host.enrollment(False)))
                    await media(Target(actor, host, None, link), peer)
    print(
        "PASS",
        "Rust" if binary else "Python",
        "EXIF, expansion rejection, separate attachments and exact image slots",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, nargs="?")
    parser.add_argument("--dist", type=Path, required=True)
    args = parser.parse_args()
    for binary in [None] + ([args.binary.resolve(strict=True)] if args.binary else []):
        with tempfile.TemporaryDirectory() as tmp, private_environment(Path(tmp)):
            asyncio.run(run(Path(tmp), binary, args.dist.resolve(strict=True)))
    finish()
