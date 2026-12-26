"""Bounded projection of Codex's non-blocking agentMessage questions.

These are not server requests: replies are ordinary user input using the
0.173.0 native TUI answer envelope. Never infer questions from message text.
"""

from __future__ import annotations

import hmac
import json
from dataclasses import dataclass, field
from uuid import NAMESPACE_URL, uuid5

ASYNC_QUESTION = "agentMessage/asyncQuestion"
START = "<send_user_message_question_reply>"
END = "</send_user_message_question_reply>"
MAX_QUESTION_BYTES = 64 * 1024
MAX_QUESTIONS = 16
MAX_ANSWER_TEXT = 16000
MAX_DISMISSALS = 512


def question_identity(item_id: str, index: int) -> str:
    return json.dumps(["request_user_input_async", item_id, index], ensure_ascii=False, separators=(",", ":"))


def parse_replies(text: str) -> list[dict]:
    """Accept only the native complete reply envelope, not quoted examples."""
    text = text.strip()
    if text.startswith("# Context from my IDE setup:\n"):
        text = text.rpartition("\n## My request for Codex:\n")[2].strip()
    if not text.startswith(START) or not text.endswith(END) or len(text.encode("utf-8")) > MAX_QUESTION_BYTES:
        return []
    try:
        data = json.loads(text[len(START) : -len(END)])
    except (ValueError, TypeError):
        return []
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or len(data) > MAX_QUESTIONS:
        return []
    result = []
    for row in data:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(k), str) for k in ("questionItemId", "question", "answer")
        ):
            return []
        try:
            identity = json.loads(row["questionItemId"])
        except (ValueError, TypeError):
            return []
        if (
            not isinstance(identity, list)
            or len(identity) != 3
            or identity[0] != "request_user_input_async"
            or not isinstance(identity[1], str)
            or type(identity[2]) is not int
            or identity[2] < 0
        ):
            return []
        result.append({**row, "questionItemId": question_identity(identity[1], identity[2])})
    return result


@dataclass
class AsyncQuestion:
    key: str
    item_id: str
    question: dict
    submitted: bool = False
    operation_id: str | None = None

    def dismissal_marker(self, key: bytes) -> bytes:
        # The native ID includes the item and question index. Growing the
        # batch changes its display header, not the user's decision.
        q = self.question
        payload = [q["id"], q["question"], [option["label"] for option in q["options"]]]
        encoded = json.dumps(payload, separators=(",", ":")).encode()
        return hmac.digest(key, encoded, "sha256")

    @classmethod
    def cards_from_item(cls, thread_id: str, item: dict) -> list[AsyncQuestion]:
        """Validate the entire item before exposing one stable card per native question ID."""
        if item.get("type") != "agentMessage" or item.get("delivery") != "async":
            return []
        item_id, raw = item.get("id"), item.get("questions")
        if (
            not isinstance(item_id, str)
            or not item_id
            or not isinstance(raw, list)
            or not 0 < len(raw) <= MAX_QUESTIONS
        ):
            return []
        questions = []
        for index, q in enumerate(raw):
            if not isinstance(q, dict) or not isinstance(q.get("title"), str) or not q["title"].strip():
                return []
            options = q.get("options")
            if options is None:
                options = []
            if not isinstance(options, list) or not all(isinstance(o, str) and o.strip() for o in options):
                return []
            identity = question_identity(item_id, index)
            if len(identity.encode("utf-8")) > 512:
                return []
            questions.append(
                {
                    "id": identity,
                    "header": f"问题 {index + 1}/{len(raw)}" if len(raw) > 1 else "问题 1",
                    "question": q["title"],
                    "isOther": True,
                    "options": [{"label": o, "description": ""} for o in options],
                }
            )
        if len(json.dumps(questions, ensure_ascii=False).encode("utf-8")) > MAX_QUESTION_BYTES:
            return []
        return [
            cls(str(uuid5(NAMESPACE_URL, json.dumps([thread_id, q["id"]], ensure_ascii=False))), item_id, q)
            for q in questions
        ]

    def public(self, unavailable: bool) -> dict:
        return {
            "key": self.key,
            "method": ASYNC_QUESTION,
            "title": "Codex 提问（异步）",
            "reason": "",
            "options": [],
            "questions": [self.question],
            "blocking": False,
            "submitted": self.submitted,
            "responseDisabled": unavailable,
        }

    def reply_text(self, answers: dict[str, list[str]] | None) -> str:
        q = self.question
        if not isinstance(answers, dict) or set(answers) != {q["id"]}:
            raise ValueError("请只提交当前问题的答案。")
        values = answers[q["id"]]
        if (
            not isinstance(values, list)
            or len(values) != 1
            or not isinstance(values[0], str)
            or not values[0].strip()
            or len(values[0]) > 8000
        ):
            raise ValueError("请输入有效答案。")
        title = (
            q["question"]
            .encode("utf-8")[:512]
            .decode("utf-8", errors="ignore")
            .replace("\r", " ")
            .replace("\n", " ")
        )
        replies = [{"answer": values[0], "question": title, "questionItemId": q["id"]}]
        text = START + "\n" + json.dumps(replies, ensure_ascii=False, separators=(",", ":")) + "\n" + END
        if len(text) > MAX_ANSWER_TEXT:
            raise ValueError("答案内容过长。")
        return text


@dataclass
class DismissedQuestions:
    """Only the current RC identity's explicit skips. No native replies."""

    key: bytes = field(repr=False)
    markers: dict[bytes, None] = field(default_factory=dict, repr=False)

    def contains(self, question: AsyncQuestion) -> bool:
        return question.dismissal_marker(self.key) in self.markers

    def remember(self, marker: bytes) -> None:
        self.markers.pop(marker, None)
        self.markers[marker] = None
        if len(self.markers) > MAX_DISMISSALS:
            self.markers.pop(next(iter(self.markers)))
