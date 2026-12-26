"""Telegram handlers and one processing run.

    python -m src.bot          # write files only (local testing)
    python -m src.bot --push   # also commit and push (GitHub Actions)

Anyone may send quiz polls. They wait in state/inbox.json until an admin sends /start;
that run adds them to the quiz database and replies with one summary.
"""
import argparse
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import storage
from .config import ConfigError, load_config
from .gitsync import SyncError, commit_and_push
from .migrate import migrate
from .parser import parse_poll
from .telegram_api import TelegramAPI, TelegramError

log = logging.getLogger("quizfetch")
PAGE_SIZE = 100  # Telegram's maximum per getUpdates call
MAX_PAGES = 50  # anything beyond this waits for the next run


def is_admin_start(message, admin_ids):
    """True for /start typed by an admin in their private chat with the bot."""
    words = (message.get("text") or "").split()
    return (
        bool(words) and words[0].split("@")[0] == "/start"
        and message.get("chat", {}).get("type") == "private"
        and message.get("from", {}).get("id") in admin_ids
        and "forward_origin" not in message
    )


def handle_updates(updates, admin_ids, inbox):
    """Queue quiz polls from anyone; return the admins who sent /start."""
    admins = set()
    for update in updates:
        message = update.get("message") or update.get("channel_post") or {}
        if is_admin_start(message, admin_ids):
            admins.add(message["from"]["id"])
        elif "poll" in message:
            quiz = parse_poll(message["poll"])
            if quiz:
                inbox.append(quiz)
    return admins


class Report:
    def __init__(self):
        self.new, self.duplicates, self.filled = [], 0, 0

    def add(self, status, quiz):
        if status == "added":
            self.new.append(quiz)
            return
        self.duplicates += 1
        if status == "filled" and not any(quiz is other for other in self.new):
            self.filled += 1

    def text(self, total):
        hidden = sum(not quiz["answer_available"] for quiz in self.new)
        lines = ["QuizFetch Complete", "",
                 f"Added: {len(self.new)}",
                 f"Duplicates: {self.duplicates}",
                 f"Hidden answers saved: {hidden}"]
        if self.filled:  # older quizzes that a re-forwarded copy supplied the answer for
            lines.append(f"Answers filled in: {self.filled}")
        lines.append(f"Total quizzes: {total}")
        return "\n".join(lines)


def run(api, config, root=".", commit=lambda message: None):
    root = Path(root)
    if migrate(root):
        commit("Migrate quiz data to the new format")
    bank = storage.QuizBank(root)
    inbox = storage.load_inbox(root)
    offset = storage.load_offset(root)
    batch = f"batch_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json"  # one new file per run
    report, admins = Report(), set()

    for _ in range(MAX_PAGES):
        updates = api.get_updates(offset)  # Telegram now deletes everything below offset
        if not updates:
            break
        admins |= handle_updates(updates, config.admin_ids, inbox)
        if admins:  # /start received: move the inbox into the quiz database
            for quiz in inbox:
                report.add(*bank.add(quiz, batch))
            inbox = []
            bank.save()
        # Last id + 1, never max(old, new): Telegram restarts ids after a quiet week.
        offset = updates[-1]["update_id"] + 1
        storage.save_inbox(root, inbox)
        storage.save_offset(root, offset)
        commit("Update quiz database" if admins else "Collect forwarded quizzes")
        if len(updates) < PAGE_SIZE:
            break

    if not admins:
        log.info("No /start from the admin. Quizzes waiting: %d", len(inbox))
        return
    log.info("Added %d, duplicates %d, total %d",
             len(report.new), report.duplicates, bank.total)
    summary = report.text(bank.total)
    for admin in admins:  # sent only after the data has been saved and pushed
        api.send_message(admin, summary)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Collect forwarded Telegram quizzes.")
    parser.add_argument("--push", action="store_true", help="commit and push the data files")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    commit = commit_and_push if args.push else (lambda message: None)
    try:
        config = load_config()
        run(TelegramAPI(config.bot_token), config, commit=commit)
    except (ConfigError, TelegramError, SyncError, storage.StorageError) as err:
        sys.exit(f"ERROR {err}")


if __name__ == "__main__":
    main()
