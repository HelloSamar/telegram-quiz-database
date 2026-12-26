"""Turn Bot API poll objects into quiz records."""


def make_quiz(question, options, correct, explanation=""):
    """Build the stored form. `correct` lists 0-based indexes; empty means Telegram hid the answer."""
    quiz = {
        "question": question,
        "options": options,
        "correct_index": correct[0] if correct else None,
        "answer_available": bool(correct),
        "explanation": explanation,
    }
    if len(correct) > 1:  # quizzes can have several correct answers (Bot API 9.6)
        quiz["correct_indices"] = correct
    return quiz


def parse_poll(poll):
    """Return a quiz record, or None for regular (non-quiz) polls.

    A hidden answer is never a reason to drop a quiz. Option count limits are left to
    Telegram (currently 1-12), so new limits cannot make the bot lose quizzes.
    """
    if poll.get("type") != "quiz":
        return None
    question = poll.get("question") or ""
    options = [option.get("text") or "" for option in poll.get("options") or []]
    if not question or not options:
        return None
    correct = poll.get("correct_option_ids")
    if correct is None and poll.get("correct_option_id") is not None:  # Bot API before 9.6
        correct = [poll["correct_option_id"]]
    correct = [i for i in correct or [] if isinstance(i, int) and 0 <= i < len(options)]
    return make_quiz(question, options, correct, poll.get("explanation") or "")
