"""Synthetic extension cases shared by isolated tests (no user content)."""

FIXTURE_TIME = 1760000000000


def chat_entries(turn_id="fixture-turn"):
    """Distinct message times, same turn, partial/missing timing, bilingual text."""
    return [
        {
            "turnId": turn_id,
            "item": {
                "id": "prompt",
                "type": "userMessage",
                "content": [{"type": "text", "text": "测试提示词"}],
            },
            "startedAtMs": FIXTURE_TIME,
            "completedAtMs": FIXTURE_TIME,
        },
        {
            "turnId": turn_id,
            "item": {
                "id": "reply",
                "type": "agentMessage",
                "text": "Fixture reply 回复\n" + "long text " * 1024,
            },
            "startedAtMs": FIXTURE_TIME + 1000,
            "completedAtMs": FIXTURE_TIME + 2500,
        },
        {
            "turnId": turn_id,
            "item": {"id": "next", "type": "agentMessage", "text": "A later fixture reply"},
            "completedAtMs": FIXTURE_TIME + 4000,
        },
        {"turnId": turn_id, "item": {"id": "unknown", "type": "agentMessage", "text": "Unknown timestamp"}},
    ]
