"""Everything on disk: quiz batches, manifest, metadata, update offset and inbox."""
import json
import os
from pathlib import Path

from .duplicate import normalize, quiz_hash
from .parser import make_quiz

QUIZ_DIR = "quizzes"
MANIFEST = "quizzes/index.json"
METADATA = "metadata.json"
OFFSET = "state/telegram_offset.json"
INBOX = "state/inbox.json"  # received quizzes waiting for the admin's /start
DATA_PATHS = ("quizzes", "state", "metadata.json")
SCHEMA_VERSION = 3


class StorageError(Exception):
    pass


def read_json(path, default):
    """A missing file gives `default`. A broken file is an error, so it is never overwritten."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except ValueError as err:
        raise StorageError(f"{path} is not valid JSON ({err}). Fix or restore it.") from None


def _write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)  # atomic


def write_json(path, data):
    _write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def write_quizzes(path, quizzes):
    """A JSON list with one quiz per line, so git diffs stay readable."""
    lines = ",\n".join(json.dumps(quiz, ensure_ascii=False) for quiz in quizzes)
    _write(path, f"[\n{lines}\n]\n" if quizzes else "[]\n")


def from_legacy(entry):
    """Convert an old [question, options, answer, explanation] row; pass anything else through."""
    if isinstance(entry, list) and len(entry) == 4:
        question, options, answer, explanation = entry
        return make_quiz(question, options, [] if answer is None else [answer], explanation)
    return entry


def problems(quiz):
    """Why `quiz` is not a valid record (empty list = valid)."""
    if not isinstance(quiz, dict):
        return ["not a quiz"]
    question, options = quiz.get("question"), quiz.get("options")
    if not isinstance(question, str) or not question.strip():
        return ["question must be non-empty text"]
    if (not isinstance(options, list) or not options
            or not all(isinstance(o, str) and o.strip() for o in options)):
        return ["options must be a list of non-empty text"]
    index, available = quiz.get("correct_index"), quiz.get("answer_available")
    if available is False:
        return [] if index is None else ["hidden answer must have correct_index null"]
    if available is not True:
        return ["answer_available must be true or false"]
    indices = quiz.get("correct_indices", [index])
    if (not isinstance(indices, list) or index not in indices
            or not all(type(i) is int and 0 <= i < len(options) for i in indices)):
        return ["correct_index out of range"]
    return []


def _copy_answer(source, target):
    """Give `target` the answer from a duplicate, matching options by text (order may differ)."""
    def position(text):
        if text in target["options"]:
            return target["options"].index(text)
        return [normalize(o) for o in target["options"]].index(normalize(text))

    indices = source.get("correct_indices", [source["correct_index"]])
    correct = [position(source["options"][i]) for i in indices]
    explanation = target.get("explanation") or source.get("explanation", "")
    target.update(make_quiz(target["question"], target["options"], correct, explanation))


class QuizBank:
    """All stored quizzes, indexed by content hash. Reads both old and new formats."""

    def __init__(self, root="."):
        self.root = Path(root)
        folder = self.root / QUIZ_DIR
        listed = read_json(self.root / MANIFEST, [])
        self.manifest = [name for name in listed if (folder / name).is_file()]
        self.manifest += sorted(
            p.name for p in folder.glob("batch_*.json") if p.name not in self.manifest)
        self.manifest_changed = self.manifest != listed
        self.files, self.index, self.legacy, self.dirty = {}, {}, set(), set()
        for name in self.manifest:
            entries = read_json(folder / name, [])
            if not isinstance(entries, list):
                raise StorageError(f"{QUIZ_DIR}/{name} must contain a JSON list.")
            if any(isinstance(entry, list) for entry in entries):
                self.legacy.add(name)
            self.files[name] = [from_legacy(entry) for entry in entries]
            for quiz in self.files[name]:
                if not problems(quiz):  # invalid entries stay in the file, untouched
                    key = quiz_hash(quiz["question"], quiz["options"])
                    self.index.setdefault(key, (name, quiz))

    @property
    def total(self):
        return sum(len(quizzes) for quizzes in self.files.values())

    def add(self, quiz, batch):
        """Store `quiz` in file `batch` unless known. Returns (status, stored quiz)."""
        key = quiz_hash(quiz["question"], quiz["options"])
        if key in self.index:
            name, stored = self.index[key]
            if quiz["answer_available"] and not stored["answer_available"]:
                _copy_answer(quiz, stored)
                self.dirty.add(name)
                return "filled", stored
            return "duplicate", stored
        if batch not in self.files:
            self.files[batch] = []
            self.manifest.append(batch)
            self.manifest_changed = True
        self.files[batch].append(quiz)
        self.index[key] = (batch, quiz)
        self.dirty.add(batch)
        return "added", quiz

    def save(self):
        """Write only what changed."""
        for name in self.dirty:
            write_quizzes(self.root / QUIZ_DIR / name, self.files[name])
        if self.dirty or self.manifest_changed:
            write_json(self.root / MANIFEST, self.manifest)
            write_json(self.root / METADATA,
                       {"version": SCHEMA_VERSION, "hashes": sorted(self.index)})
        self.dirty, self.manifest_changed = set(), False


def load_offset(root="."):
    state = read_json(Path(root) / OFFSET, None)
    if state is None:  # first run after upgrading: the offset used to live in metadata.json
        state = {"offset": read_json(Path(root) / METADATA, {}).get("update_offset", 0)}
    return int(state["offset"])


def save_offset(root, offset):
    write_json(Path(root) / OFFSET, {"offset": offset})


def load_inbox(root="."):
    return read_json(Path(root) / INBOX, [])


def save_inbox(root, quizzes):
    write_quizzes(Path(root) / INBOX, quizzes)
