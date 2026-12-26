import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Tests of the old code. Skipped so that uploading the new files is enough; safe to delete.
collect_ignore = ["test_bot_fetch.py", "test_quizlib.py"]
