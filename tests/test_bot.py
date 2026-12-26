import json
import subprocess

import pytest

from helpers import ADMIN, STRANGER, FakeTelegram, message, poll, quiz, start
from src.bot import run
from src.config import Config
from src.gitsync import SyncError, commit_and_push
from src.storage import from_row

CONFIG = Config("1:x", frozenset({ADMIN}))


def read(root, name):
    return json.loads((root / name).read_text(encoding="utf-8"))


def bank(root):
    names = read(root, "quizzes/index.json")
    return [from_row(row) for name in names for row in read(root, f"quizzes/{name}")]


def test_anyone_can_send_but_only_admin_start_processes(tmp_path):
    api = FakeTelegram(quiz(10, question="From stranger?"), start(11, STRANGER))
    run(api, CONFIG, tmp_path)
    assert bank(tmp_path) == [] and api.sent == []
    assert [row[0] for row in read(tmp_path, "state/inbox.json")] == ["From stranger?"]

    api.queue += [quiz(12, correct=[1]), start(13)]
    run(api, CONFIG, tmp_path)
    assert [q["question"] for q in bank(tmp_path)] == ["From stranger?", "Q1?"]
    assert read(tmp_path, "state/inbox.json") == []
    assert api.sent == [(ADMIN, "QuizFetch Complete\n\nAdded: 2\nDuplicates: 0\n"
                                "Hidden answers saved: 1\nTotal quizzes: 2")]


def saved_rows(root):
    [name] = read(root, "quizzes/index.json")
    return (root / "quizzes" / name).read_text(encoding="utf-8")


def test_saved_as_one_row_per_line(tmp_path):
    explanation = ("GIGO (Garbage In, Garbage Out): wrong or poor input data "
                   "always produces wrong or poor output.")
    api = FakeTelegram(
        quiz(1, question="Faulty inputs lead to faulty results. It is known as _______",
             options=("Diligence", "Versatility", "GIGO", "None of the Above"),
             correct=[2], explanation=explanation),
        quiz(2, question="Hidden?", options=("A", "B")),
        start(3))
    run(api, CONFIG, tmp_path)
    assert saved_rows(tmp_path) == (
        '[\n["Faulty inputs lead to faulty results. It is known as _______", '
        '["Diligence", "Versatility", "GIGO", "None of the Above"], 2, '
        f'"{explanation}"],\n["Hidden?", ["A", "B"], null, ""]\n]\n')


def test_several_correct_answers_are_kept(tmp_path):
    run(FakeTelegram(quiz(1, options=("a", "b", "c"), correct=[0, 2]), start(2)), CONFIG, tmp_path)
    assert saved_rows(tmp_path) == '[\n["Q1?", ["a", "b", "c"], 0, "", [0, 2]]\n]\n'
    assert bank(tmp_path)[0]["correct_indices"] == [0, 2]


@pytest.mark.parametrize("command", [
    message(2, ADMIN, chat_type="group", text="/start"),
    message(2, ADMIN, text="/start", forward_origin={"type": "user"}),
    message(2, ADMIN, text="please /start"),
    message(2, STRANGER, text="/start@QuizFetchBot"),
])
def test_other_messages_do_not_trigger(tmp_path, command):
    api = FakeTelegram(quiz(1), command)
    run(api, CONFIG, tmp_path)
    assert api.sent == [] and bank(tmp_path) == []


def test_exactly_one_report_for_repeated_start(tmp_path):
    api = FakeTelegram(start(1), quiz(2), start(3), start(4))
    run(api, CONFIG, tmp_path)
    assert len(api.sent) == 1 and "Added: 1" in api.sent[0][1]


def test_duplicates_and_later_answer(tmp_path):
    first = dict(question="Q90/100: Capital of  France?", options=("Paris", "Rome"))
    run(FakeTelegram(quiz(1, **first), quiz(2, **first), start(3)), CONFIG, tmp_path)
    assert len(bank(tmp_path)) == 1
    # Same quiz from another series, options shuffled, now closed so the answer is visible.
    again = poll("[3/10] capital of france?", ("rome", "paris"), correct=[1], explanation="e")
    api = FakeTelegram(message(4, poll=again), start(5))
    run(api, CONFIG, tmp_path)
    assert api.sent[0][1] == ("QuizFetch Complete\n\nAdded: 0\nDuplicates: 1\n"
                              "Hidden answers saved: 0\nAnswers filled in: 1\nTotal quizzes: 1")
    [saved] = bank(tmp_path)
    assert saved["options"] == ["Paris", "Rome"] and saved["correct_index"] == 0
    assert saved["answer_available"] and saved["explanation"] == "e"


def test_processed_updates_are_not_read_again(tmp_path):
    api = FakeTelegram(quiz(500), start(501))
    run(api, CONFIG, tmp_path)
    assert read(tmp_path, "state/telegram_offset.json") == {"offset": 502}
    run(api, CONFIG, tmp_path)
    assert api.offsets[-1] == 502 and api.queue == [] and len(api.sent) == 1


def test_offset_recovers_when_telegram_restarts_ids(tmp_path):
    run(FakeTelegram(quiz(522527846)), CONFIG, tmp_path)
    api = FakeTelegram(quiz(1000, question="After a quiet week?"), start(1001))
    run(api, CONFIG, tmp_path)
    assert read(tmp_path, "state/telegram_offset.json") == {"offset": 1002}
    run(api, CONFIG, tmp_path)
    assert len(api.sent) == 1 and api.queue == []  # not replayed


def test_more_than_one_page(tmp_path):
    updates = [quiz(i, question=f"Question {i}?") for i in range(1, 251)] + [start(251)]
    api = FakeTelegram(*updates)
    run(api, CONFIG, tmp_path)
    assert len(bank(tmp_path)) == 250 and len(api.sent) == 1
    assert "Added: 250" in api.sent[0][1] and "Total quizzes: 250" in api.sent[0][1]
    assert len([p for p in (tmp_path / "quizzes").glob("batch_*.json")]) == 1


def test_each_page_is_saved_before_telegram_deletes_it(tmp_path):
    api = FakeTelegram(*[quiz(i, question=f"Question {i}?") for i in range(1, 251)])
    at_commit = []

    def commit(_):
        inbox = tmp_path / "state/inbox.json"
        saved = len(read(tmp_path, "state/inbox.json")) if inbox.exists() else 0
        at_commit.append((saved, len(api.queue)))

    run(api, CONFIG, tmp_path, commit)
    assert at_commit[1:] == [(100, 250), (200, 150), (250, 50)]  # [0] is the migration


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True,
                          capture_output=True, text=True).stdout


def clone(remote, path):
    git(remote.parent, "clone", "-q", str(remote), str(path))
    git(path, "config", "user.name", "t")
    git(path, "config", "user.email", "t@example.com")
    return path


@pytest.fixture
def remote(tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    seed = clone(remote, tmp_path / "seed")
    git(seed, "checkout", "-q", "-b", "main")
    (seed / "README").write_text("x")
    git(seed, "add", "-A")
    git(seed, "commit", "-qm", "init")
    git(seed, "push", "-q", "-u", "origin", "main")
    return remote


def test_failed_push_loses_nothing(tmp_path, remote):
    api = FakeTelegram(quiz(1), start(2))
    first = clone(remote, tmp_path / "run1")

    def broken(message):
        if "Migrate" not in message:
            raise SyncError("push rejected")

    with pytest.raises(SyncError):
        run(api, CONFIG, first, broken)
    assert len(api.queue) == 2 and api.sent == []  # still on Telegram, nothing reported

    second = clone(remote, tmp_path / "run2")  # a fresh GitHub runner
    run(api, CONFIG, second, lambda m: commit_and_push(m, second))
    assert len(api.sent) == 1
    pushed = clone(remote, tmp_path / "check")
    assert [q["question"] for q in bank(pushed)] == ["Q1?"]


def test_push_rebases_when_the_branch_moved(tmp_path, remote):
    mine = clone(remote, tmp_path / "mine")
    other = clone(remote, tmp_path / "other")
    (other / "README").write_text("edited meanwhile")
    git(other, "commit", "-qam", "edit")
    git(other, "push", "-q")
    run(FakeTelegram(quiz(1), start(2)), CONFIG, mine, lambda m: commit_and_push(m, mine))
    pushed = clone(remote, tmp_path / "check")
    assert (pushed / "README").read_text() == "edited meanwhile" and len(bank(pushed)) == 1
