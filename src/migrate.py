"""Upgrade data written by earlier versions. Safe to run repeatedly.

    python -m src.migrate

The bot also runs this itself at the start of every run.
"""
from pathlib import Path

from . import storage


def migrate(root="."):
    """Return True if anything changed. No quiz or file is deleted."""
    root = Path(root)
    changed = False
    if not (root / storage.OFFSET).exists():  # before metadata.json is rewritten below
        storage.save_offset(root, storage.load_offset(root))
        changed = True
    version = storage.read_json(root / storage.METADATA, {}).get("version")
    bank = storage.QuizBank(root)
    if bank.legacy or version != storage.SCHEMA_VERSION:
        bank.dirty |= bank.legacy  # rewrite old rows as objects, in the same files
        bank.manifest_changed = True  # rewrites metadata.json with the new hashes
        bank.save()
        changed = True
    return changed


if __name__ == "__main__":
    print("Migrated." if migrate() else "Already up to date.")
