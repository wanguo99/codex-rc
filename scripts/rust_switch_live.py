"""Admit real work on a synthetic SSH target during the offline Linux update check."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import threading
import time
from uuid import uuid4

from websockets.exceptions import ConnectionClosed

import rust_switch_fixture as fx
from rust_fixture import ACTIVE, ENROLL, SOCKET, TURN, Fixture
from rust_switch_faults import BUSY, DB, database
from rust_switch_fixture import check


class Target(Fixture):
    """Only the synthetic target can withhold and then settle this one operation."""

    def __init__(self, root, case):
        super().__init__(root)
        self.case = case
        self.loop = asyncio.get_running_loop()
        self.reader = None
        self.failed = False
        self.arrived = threading.Event()
        self.reply = None
        if case == "in-flight":
            self.pending = None

    async def handle(self, ws):
        # Delay just the selected reply, not the read loop. Owner receipt
        # queries still need their own account proofs on the same channel.
        self.clients.add(ws)
        try:
            async for raw in ws:
                frame = json.loads(raw)
                self.frames.append(frame)
                method = frame.get("method")
                if not method:
                    check(self.pending and frame["id"] == self.pending["id"], "unknown interaction")
                    self.responses.append(frame)
                    self.hold(
                        ws,
                        {
                            "method": "serverRequest/resolved",
                            "params": {"threadId": ACTIVE, "requestId": frame["id"]},
                        },
                    )
                elif "id" in frame:
                    params = frame.get("params", {})
                    if method == "initialize" and params["capabilities"] == {"experimentalApi": True}:
                        check(self.reader is None, "unexpected history connection")
                        self.reader = ws
                        result = {"userAgent": "synthetic/1"}
                    else:
                        if ws is self.reader:
                            check(
                                method in {"thread/items/list", "account/read"}, "unexpected history request"
                            )
                        result = await self.rpc(ws, method, params)
                    reply = {"id": frame["id"], "result": result}
                    if method == "turn/steer":
                        check(
                            params["threadId"] == ACTIVE and params["expectedTurnId"] == TURN,
                            "wrong native destination",
                        )
                        self.hold(ws, reply)
                    else:
                        await ws.send(json.dumps(reply))
        except ConnectionClosed:
            pass
        except Exception:
            self.failed = True
            raise
        finally:
            self.clients.discard(ws)

    def hold(self, ws, reply):
        check(ws is not self.reader and self.reply is None, "duplicate submission or wrong channel")
        self.reply = (ws, json.dumps(reply))
        self.arrived.set()

    async def release(self):
        ws, reply = self.reply
        self.pending = None
        await ws.send(reply)

    def configure(self):
        pin = self.root / "known_hosts"
        fx.private(pin, 0o600)
        with fx.CONFIG.open("a") as stream:
            stream.write(f'ssh_known_hosts="{pin}"\n')

    def prepare(self, web):
        link = web.post(ENROLL, self.enrollment(False), expected=201)
        check(
            link["state"] == "online"
            and self.paths == [SOCKET, SOCKET]
            and len(self.auth) == 1
            and self.reader is not None,
            "missing primary or history SSH connection",
        )
        target = link["targetId"]
        base = f"targets/{target}"
        check(web.get(base + "/active-threads")["loadedIds"] == [ACTIVE], "wrong active thread")
        thread = base + "/threads/" + ACTIVE
        body = dict(operationId=str(uuid4()), connectionEpoch=link["connectionEpoch"])
        if self.case == "in-flight":
            version = web.get(thread + "/control")["inputVersion"]
            body.update(text="Fixture continuation", inputVersion=version, expectedTurnId=TURN)
            return target, thread + "/messages", body
        (request,) = web.get(thread + "/interactions")["pending"]
        body.update(choice="decline", contextVersion=request["contextVersion"])
        return target, thread + "/interactions/" + request["key"] + "/responses", body

    @contextmanager
    def submitting(self, web, report):
        target, route, body = self.prepare(web)
        operation = body["operationId"]
        expected = BUSY[self.case]
        observer = fx.Web(web.port)
        observer.device, observer.cookies = web.device, web.cookies.copy()
        path = f"targets/{target}/operations/{operation}"

        observations = []
        executors = set()

        def receipt(status):
            # The exact receipt also runs the same scoped reconciliation as
            # the periodic orphan sweep. A fabricated row cannot pass this.
            current = observer.get(path)
            check(
                current["state"] == status
                and current["operationId"] == operation
                and current["threadId"] == ACTIVE,
                "lost or mismatched receipt",
            )
            observations.append(current["state"])

        def state():
            with database(DB, "ro") as db:
                rows = db.execute(
                    """SELECT state, executor_id, actor_device, origin_epoch, thread_id
                       FROM central_operations WHERE target_id=? AND operation_id=?""",
                    (target, operation),
                ).fetchall()
            check(len(rows) == 1, "expected one admitted operation")
            status, executor, device, epoch, thread = rows[0]
            executors.add(executor)
            check(
                executor
                and len(executors) == 1
                and device == web.device
                and epoch == body["connectionEpoch"]
                and thread == ACTIVE,
                "wrong submission identity",
            )
            return status

        with ThreadPoolExecutor(max_workers=1) as sender:
            sent = sender.submit(web.post, route, body, timeout=30)
            try:
                check(self.arrived.wait(8), "missing native request")
                if self.case == "waiting":
                    check(sent.result(timeout=5)["state"] == expected, "missing confirmation wait")
                receipt(expected)
                report["pendingBeforeWorker"] = state()
                check(report["pendingBeforeWorker"] == expected, "submission changed before worker")
                yield
                receipt(expected)
                report["pendingAfterWorker"] = state()
                check(report["pendingAfterWorker"] == expected, "pending operation changed during install")
                check(sent.done() == (self.case == "waiting"), "unexpected client receipt")
            finally:
                if self.arrived.is_set():
                    asyncio.run_coroutine_threadsafe(self.release(), self.loop).result(timeout=5)
            result = sent.result(timeout=8)
            check(
                result["operationId"] == operation
                and result["state"] == ("confirmed" if self.case == "in-flight" else expected),
                "mismatched receipt",
            )
        deadline = time.monotonic() + 5
        while state() != "confirmed":
            check(time.monotonic() < deadline, "operation did not settle")
            time.sleep(0.04)
        receipt("confirmed")
        check(
            not self.failed
            and not self.calls("turn/start")
            and not self.unexpected
            and len(self.calls("turn/steer")) == int(self.case == "in-flight")
            and self.responses
            == ([{"id": 42, "result": {"decision": "decline"}}] if self.case == "waiting" else []),
            "unexpected native action or repeat",
        )
        report.update(
            sshTarget=True,
            settled=observations[-1],
            nativeSubmissions=len(self.calls("turn/steer")) + len(self.responses),
            receiptChecks=len(observations),
        )


def exercise(case, inside):
    fx.isolated()
    check(case in BUSY, "unexpected live case")

    async def run():
        root = fx.RUN / "target"
        root.mkdir(mode=0o700)
        async with Target(root, case).listen() as target:
            return await asyncio.to_thread(inside, case, target)

    return asyncio.run(run())
