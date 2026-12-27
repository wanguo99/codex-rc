import unittest

from codex_rc.server.live_transcript import (
    TranscriptStream,
    attached_thread,
    live_patch,
    live_projection,
)
from codex_rc.events import TranscriptSubscribe, WorkbenchPing, client_message
from codex_rc.sessions import SessionManager, ThreadState


class LiveTranscriptTests(unittest.TestCase):
    def test_body_sequence_tracks_window_replacement_and_not_activity_only_changes(self):
        stream = TranscriptStream()
        other = TranscriptStream()
        self.assertNotEqual(stream.stream_id, other.stream_id)

        def window(*items):
            return [{"id": "turn", "items": [{"id": name, "text": name} for name in items]}]

        before = window("a", "b")
        after = window("b", "c")
        latest = window("x", "y")
        expected = {"streamId": stream.stream_id, "seq": 1}
        self.assertEqual(
            stream.advance(None, live_patch(None, before)), {**expected, "resetReason": "initial"}
        )
        self.assertEqual(stream.advance(before, None), {**expected, "baseSeq": 1})
        self.assertEqual(
            stream.advance(before, live_patch(before, after)),
            {**expected, "seq": 2, "resetReason": "window"},
        )
        self.assertEqual(
            stream.advance(after, live_patch(after, latest)),
            {**expected, "seq": 3, "resetReason": "gap"},
        )
        self.assertEqual(
            stream.advance(None, live_patch(None, latest)),
            {**expected, "seq": 4, "resetReason": "reattach"},
        )
        self.assertEqual(
            stream.advance(latest, live_patch(latest, window("x", "y", "z"))),
            {**expected, "seq": 5, "baseSeq": 4},
        )

    def test_native_retry_is_scoped_transient_and_clears_in_live_patches(self):
        manager = SessionManager(frozenset({"fixture"}))
        state = manager.states["fixture"] = ThreadState(
            "fixture", {"id": "fixture", "status": {"type": "active"}}, attached=True
        )

        def emit(method, **params):
            manager.event(
                {"method": method, "params": {"threadId": "fixture", **params}}, manager.last_seq + 1
            )
            return live_projection(state)

        def retry(text="Reconnecting... 1/5", turn="turn", flag=True):
            return emit(
                "error",
                turnId=turn,
                willRetry=flag,
                error={"message": text, "additionalDetails": "private-detail"},
            )

        start = emit("turn/started", turn={"id": "turn", "status": "inProgress", "items": []})
        self.assertEqual(retry(turn="stale"), start)
        self.assertEqual(retry(flag="true"), start)
        first = retry()
        self.assertEqual(live_patch(start, first)["turns"][0]["retryProgress"], "1/5")
        self.assertNotIn("private-detail", str(first))
        self.assertNotIn("failureMessage", first[0])
        self.assertEqual(retry("Reconnecting… 2/5")[0]["retryProgress"], "2/5")
        unknown = retry("temporary network failure")
        self.assertEqual(unknown[0]["retryProgress"], "")
        self.assertNotIn("network failure", str(unknown))
        self.assertEqual(emit("item/reasoning/textDelta", turnId="stale"), unknown)
        resumed = emit("item/reasoning/textDelta", turnId="turn")
        self.assertIsNone(live_patch(unknown, resumed)["turns"][0]["retryProgress"])
        retry()
        self.assertIsNone(
            emit("item/agentMessage/delta", turnId="turn", itemId="reply", delta="text")[0]["retryProgress"]
        )
        retry()
        self.assertIsNone(retry(flag=False)[0]["retryProgress"])
        retry()
        done = emit(
            "turn/completed",
            turn={"id": "turn", "status": "failed", "error": {"message": "final failure"}, "items": []},
        )
        self.assertIsNone(done[0]["retryProgress"])
        self.assertEqual(done[0]["failureMessage"], "final failure")
        self.assertEqual(retry(), done)

    def test_native_deltas_are_scoped_and_sent_as_suffixes(self):
        manager = SessionManager(frozenset({"fixture"}))
        state = manager.states["fixture"] = ThreadState(
            "fixture", {"id": "fixture", "status": {"type": "active"}}, attached=True
        )
        manager.event(
            {
                "method": "turn/started",
                "params": {
                    "threadId": "fixture",
                    "turn": {"id": "turn", "status": "inProgress", "items": []},
                },
            },
            1,
        )

        def delta(text, seq):
            manager.event(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": "fixture", "turnId": "turn", "itemId": "reply", "delta": text},
                },
                seq,
            )

        delta("第一行", 2)
        first = live_projection(attached_thread(manager, "fixture"))
        self.assertEqual(first[0]["items"][0]["text"], "第一行")
        self.assertTrue(live_patch(None, first)["reset"])
        delta("\n第二行", 3)
        second = live_projection(attached_thread(manager, "fixture"))
        patch = live_patch(first, second)
        self.assertFalse(patch["reset"])
        self.assertEqual(patch["turns"][0]["items"][0]["delta"], "\n第二行")
        self.assertNotIn("text", patch["turns"][0]["items"][0])
        self.assertEqual(manager.last_control_seq, 1)
        self.assertEqual(manager.last_seq, 3)
        self.assertIsNone(live_patch(second, second))
        manager.event(
            {
                "method": "item/completed",
                "params": {
                    "threadId": "fixture",
                    "turnId": "turn",
                    "item": {"id": "reply", "type": "agentMessage", "text": "第一行\n第二行!"},
                },
            },
            4,
        )
        done = live_projection(attached_thread(manager, "fixture"))
        self.assertEqual(done[0]["items"][0]["status"], "completed")
        delta("ignored late delta", 5)
        self.assertEqual(live_projection(attached_thread(manager, "fixture")), done)
        state.attached = False
        self.assertEqual(live_projection(attached_thread(manager, "fixture")), [])
        with self.assertRaises(KeyError):
            attached_thread(manager, "foreign")

    def test_long_stream_sends_only_new_text_and_turn_completion_finalizes(self):
        manager = SessionManager()
        state = manager.states["fixture"] = ThreadState(
            "fixture", {"id": "fixture", "status": {"type": "active"}}, attached=True
        )
        state.absorb_turn({"id": "turn", "status": "inProgress", "items": []})
        previous = live_projection(attached_thread(manager, "fixture"))
        text = ""
        for seq in range(1, 101):
            chunk = f"第 {seq} 行\n"
            manager.event(
                {
                    "method": "item/agentMessage/delta",
                    "params": {"threadId": "fixture", "turnId": "turn", "itemId": "reply", "delta": chunk},
                },
                seq,
            )
            current = live_projection(attached_thread(manager, "fixture"))
            patch = live_patch(previous, current)
            item = patch["turns"][0]["items"][0]
            self.assertEqual(item.get("delta", item.get("text")), chunk)
            text += chunk
            previous = current
        self.assertEqual(previous[0]["items"][0]["text"], text)
        state.absorb_turn(
            {"id": "turn", "status": "completed", "startedAt": 1000, "completedAt": 1330, "items": []}
        )
        final = live_projection(attached_thread(manager, "fixture"))
        self.assertEqual(final[0]["items"][0]["status"], "completed")
        self.assertEqual(final[0]["durationMs"], 330000)
        self.assertEqual(live_patch(previous, final)["turns"][0]["items"][0]["delta"], "")

    def test_subscription_rejects_non_read_only_or_unbounded_payload(self):
        self.assertEqual(
            client_message('{"type":"transcript.subscribe","subscription":1,"scope":null}'),
            TranscriptSubscribe(type="transcript.subscribe", subscription=1, scope=None),
        )
        self.assertEqual(
            client_message('{"type":"workbench.ping","sequence":1}'),
            WorkbenchPing(type="workbench.ping", sequence=1),
        )
        for raw in (
            '{"type":"workbench.ping","sequence":1,"scope":null}',
            '{"type":"workbench.ping","sequence":true}',
            '{"type":"workbench.ping","sequence":"1"}',
            '{"type":"workbench.ping","sequence":0}',
            '{"type":"workbench.ping","sequence":9007199254740992}',
            '{"type":"workbench.pong","sequence":1}',
            '{"type":"turn/start","subscription":1,"scope":null}',
            '{"type":"transcript.subscribe","subscription":1,"scope":{}}',
            '{"type":"transcript.subscribe","subscription":1,"scope":null,"activity":"true"}',
            "x" * 2049,
        ):
            with self.assertRaises(ValueError):
                client_message(raw)
