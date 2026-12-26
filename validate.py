"""Check every quiz file and the inbox. Exit status 1 on any problem (used in CI)."""
import sys
from pathlib import Path

from src import storage


def main():
    paths = sorted(p for p in Path(storage.QUIZ_DIR).glob("*.json") if p.name != "index.json")
    inbox = Path(storage.INBOX)
    paths += [inbox] if inbox.exists() else []
    bad = total = 0
    for path in paths:
        entries = storage.read_json(path, [])
        if not isinstance(entries, list):
            bad += 1
            print(f"{path}: must be a JSON list")
            continue
        for i, entry in enumerate(entries):
            total += 1
            found = storage.problems(storage.from_legacy(entry))
            if found:
                bad += 1
                print(f"{path} #{i}: {'; '.join(found)}")
    print(f"{len(paths)} files, {total} quizzes checked, {bad} invalid")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
