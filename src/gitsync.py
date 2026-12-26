"""Commit and push the data files.

The bot pushes each batch of updates before it asks Telegram for the next one, and only
that next request makes Telegram delete the batch. A failed run therefore loses nothing.
"""
import subprocess
from pathlib import Path

from .storage import DATA_PATHS


class SyncError(Exception):
    pass


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)


def _checked(root, *args):
    result = _git(root, *args)
    if result.returncode:
        raise SyncError(f"git {args[0]} failed: {result.stderr.strip()}")
    return result


def commit_and_push(message, root="."):
    paths = [p for p in DATA_PATHS if (Path(root) / p).exists()]
    _checked(root, "add", "-A", "--", *paths)
    if _git(root, "diff", "--cached", "--quiet").returncode == 0:
        return  # nothing changed
    _checked(root, "commit", "-m", message)
    for _ in range(3):
        push = _git(root, "push")
        if push.returncode == 0:
            return
        if _git(root, "pull", "--rebase").returncode:  # someone edited the same lines
            _git(root, "rebase", "--abort")
            break
    raise SyncError(f"git push failed: {push.stderr.strip()}")
