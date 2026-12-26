import json
import shutil
from pathlib import Path

import pytest

from helpers import poll
from src import storage
from src.config import ConfigError, load_config
from src.duplicate import quiz_hash
from src.migrate import migrate
from src.parser import parse_poll

REPO = Path(__file__).resolve().parent.parent


def test_parse_answer_forms():
    assert parse_poll(poll(correct=[1]))["correct_index"] == 1
    assert parse_poll(poll(correct_option_id=0))["correct_index"] == 0  # older servers
    hidden = parse_poll(poll())
    assert hidden["correct_index"] is None and hidden["answer_available"] is False
    several = parse_poll(poll(options=("a", "b", "c"), correct=[0, 2]))
    assert several["correct_index"] == 0 and several["correct_indices"] == [0, 2]
    assert storage.problems(several) == []


@pytest.mark.parametrize("count", [1, 10, 11, 12])
def test_every_telegram_option_count_is_accepted(count):
    record = parse_poll(poll(options=[str(i) for i in range(count)]))
    assert len(record["options"]) == count and storage.problems(record) == []


def test_regular_polls_are_ignored():
    assert parse_poll(poll(type="regular")) is None


def test_hash_normalisation():
    base = quiz_hash("What is  X?", ["Alpha", "Beta"])
    assert base == quiz_hash("  what is x? ", ["beta", " ALPHA "])
    assert base == quiz_hash("[2/20] What is X?", ["Alpha", "Beta"])
    assert base == quiz_hash("Q7/100: What is X?", ["Alpha", "Beta"])
    assert base != quiz_hash("What is Y?", ["Alpha", "Beta"])
    assert base != quiz_hash("What is X?", ["Alpha", "Gamma"])


def test_hash_keeps_meaningful_differences():
    assert quiz_hash("[1/2] + [1/4] = ?", ["a"]) != quiz_hash("[1/8] + [1/4] = ?", ["a"])
    assert quiz_hash("Value of x²?", ["a"]) != quiz_hash("Value of x2?", ["a"])
    assert quiz_hash("Pick", ["its", "Its"]) != quiz_hash("Pick", ["its", "ITS"])


def test_existing_repository_data_survives_migration(tmp_path):
    shutil.copytree(REPO / "quizzes", tmp_path / "quizzes")
    shutil.copy(REPO / "metadata.json", tmp_path / "metadata.json")
    before = storage.QuizBank(tmp_path)
    old = [q for name in before.manifest for q in before.files[name]]
    offset = storage.load_offset(tmp_path)

    migrate(tmp_path)

    after = storage.QuizBank(tmp_path)
    assert [q for name in after.manifest for q in after.files[name]] == old
    assert not after.outdated and storage.load_offset(tmp_path) == offset
    meta = json.loads((tmp_path / "metadata.json").read_text())
    assert meta["version"] == storage.SCHEMA_VERSION
    assert migrate(tmp_path) is False  # idempotent


def test_converts_objects_back_to_rows(tmp_path):
    (tmp_path / "quizzes").mkdir()
    batch = tmp_path / "quizzes/batch_1.json"
    batch.write_text(json.dumps([
        {"question": "Q?", "options": ["a", "b"], "correct_index": 1,
         "answer_available": True, "explanation": "why"},
        {"question": "H?", "options": ["a", "b"], "correct_index": None,
         "answer_available": False, "explanation": ""}]))
    (tmp_path / "quizzes/index.json").write_text('["batch_1.json"]')
    (tmp_path / "metadata.json").write_text('{"version": 3, "hashes": []}')
    assert migrate(tmp_path) is True
    assert batch.read_text() == (
        '[\n["Q?", ["a", "b"], 1, "why"],\n["H?", ["a", "b"], null, ""]\n]\n')


def test_old_rows_stay_and_offset_is_seeded(tmp_path):
    (tmp_path / "quizzes").mkdir()
    batch = tmp_path / "quizzes/batch_00000000_migrated.json"
    batch.write_text('[["Q?", ["a", "b"], 1, "why"]]')
    (tmp_path / "quizzes/index.json").write_text('["batch_00000000_migrated.json"]')
    (tmp_path / "metadata.json").write_text('{"version": 2, "update_offset": 77, "hashes": ["x"]}')
    assert migrate(tmp_path) is True
    assert batch.read_text() == '[["Q?", ["a", "b"], 1, "why"]]'
    assert storage.load_offset(tmp_path) == 77
    meta = json.loads((tmp_path / "metadata.json").read_text())
    assert meta["hashes"] == [quiz_hash("Q?", ["a", "b"])] and "update_offset" not in meta


def test_corrupt_file_is_never_overwritten(tmp_path):
    (tmp_path / "quizzes").mkdir()
    (tmp_path / "quizzes/index.json").write_text("[oops")
    with pytest.raises(storage.StorageError):
        storage.QuizBank(tmp_path)
    assert (tmp_path / "quizzes/index.json").read_text() == "[oops"


def test_config():
    config = load_config({"BOT_TOKEN": " 123:abc-DEF_1 ", "ALLOWED_USER_IDS": "1, 2"})
    assert config.admin_ids == {1, 2} and "abc" not in repr(config)
    assert load_config({"BOT_TOKEN": "123:abc", "ALLOWED_USER_IDS": "1,-100,"}).admin_ids == {1, -100}
    for env in ({"ALLOWED_USER_IDS": "1"}, {"BOT_TOKEN": "123:a b", "ALLOWED_USER_IDS": "1"},
                {"BOT_TOKEN": "123:abc"}, {"BOT_TOKEN": "123:abc", "ALLOWED_USER_IDS": "@me"}):
        with pytest.raises(ConfigError):
            load_config(env)
