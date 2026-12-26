"""Content-based duplicate detection."""
import hashlib
import json
import re
import unicodedata

# "[3/10] " (added by @QuizBot) and "Q90/100: " change between runs of the same quiz.
# The last lookahead keeps sums such as "[1/2] + [1/4] = ?" intact.
_COUNTER = re.compile(
    r"^\s*(?:\[\s*\d+\s*/\s*\d+\s*\]|q\s*\.?\s*\d+\s*/\s*\d+\s*[:.)\-])(?!\s*[+*/=×÷^-])",
    re.IGNORECASE,
)


def _squash(text):
    """Unify Unicode forms and collapse all whitespace."""
    text = unicodedata.normalize("NFC", text).replace("\u200b", "").replace("\ufeff", "")
    return " ".join(text.split())


def normalize(text):
    return _squash(text).casefold()


def quiz_hash(question, options):
    """Same question and same set of options, in any order, gives the same hash."""
    question = normalize(_COUNTER.sub("", question)) or normalize(question)
    exact = [_squash(option) for option in options]
    folded = [option.casefold() for option in exact]
    # Keep capitals when they are the only thing telling two options apart ("its" / "Its").
    chosen = folded if len(set(folded)) == len(set(exact)) else exact
    payload = json.dumps([question, sorted(chosen)], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
