"""Fake Telegram data and server for the tests."""
ADMIN, STRANGER = 42, 999


def poll(question="Q1?", options=("a", "b"), correct=None, **extra):
    """A quiz poll; correct=None means Telegram hid the answer."""
    data = {"type": "quiz", "question": question,
            "options": [{"text": o} for o in options], **extra}
    if correct is not None:
        data["correct_option_ids"] = correct
    return data


def message(update_id, user=STRANGER, chat_type="private", **content):
    chat = {"id": user if chat_type == "private" else -100, "type": chat_type}
    return {"update_id": update_id,
            "message": {"message_id": update_id, "chat": chat, "from": {"id": user}, **content}}


def quiz(update_id, user=STRANGER, **kwargs):
    return message(update_id, user, poll=poll(**kwargs))


def start(update_id, user=ADMIN, **content):
    return message(update_id, user, text="/start", **content)


class FakeTelegram:
    """Follows the offset rules of the official Bot API server (td/db/TQueue.cpp)."""

    def __init__(self, *updates):
        self.queue = list(updates)
        self.offsets, self.sent = [], []

    def get_updates(self, offset, limit=100):
        self.offsets.append(offset)
        # Ids below `offset` are deleted, unless the offset is far ahead of the newest update.
        if self.queue and offset <= self.queue[-1]["update_id"] + 10:
            self.queue = [u for u in self.queue if u["update_id"] >= offset]
        return self.queue[:limit]

    def send_message(self, chat_id, text):
        self.sent.append((chat_id, text))
