"""Pure helpers (no network) so they can be unit-tested."""
import hashlib
from datetime import datetime, timezone
import json
import os
import re

MIN_OPTIONS = 2
MAX_OPTIONS = 10
METADATA_VERSION = 2


def text_of(value):
    return getattr(value, "text", value) or ""


def content_hash(question, options, explanation=""):
    norm = lambda s: re.sub(r"\s+", " ", str(s)).strip().casefold()
    payload = json.dumps([norm(question), sorted(norm(o) for o in options), norm(explanation)], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def parse_bot_poll(poll, message_id=None, date=None, source=""):
    if poll.get("type") != "quiz":
        return None, "not a quiz"
    ids = poll.get("correct_option_ids")
    if ids is None and poll.get("correct_option_id") is not None:
        ids = [poll["correct_option_id"]]
    if not ids:
        return None, "correct answer hidden"
    options = [text_of(o.get("text") if isinstance(o, dict) else o) for o in poll.get("options", [])]
    question = text_of(poll.get("question"))
    explanation = poll.get("explanation") or ""
    return {"id": content_hash(question, options, explanation), "question": question, "options": options, "answer": ids[0], "explanation": explanation, "source": source, "message_id": message_id, "date": datetime.fromtimestamp(date, timezone.utc).isoformat() if date else None, "version": METADATA_VERSION}, None


def validate_quiz(q):
    problems=[]
    for key in ("id","question","options","answer"):
        if key not in q: problems.append(f"missing '{key}'")
    if problems: return problems
    if not isinstance(q["question"], str) or not q["question"].strip(): problems.append("empty question")
    opts=q["options"]
    if not isinstance(opts,list) or not MIN_OPTIONS <= len(opts) <= MAX_OPTIONS: problems.append("invalid options")
    else:
        if any(not isinstance(o,str) or not o.strip() for o in opts): problems.append("invalid option")
        if len({o.strip().casefold() for o in opts}) != len(opts): problems.append("duplicate options")
        if not isinstance(q["answer"],int) or not 0 <= q["answer"] < len(opts): problems.append("answer index out of range")
    return problems


def to_row(q):
    return [q["question"], q["options"], q["answer"], q.get("explanation", "")]


def to_compact(quizzes):
    return [to_row(q) for q in quizzes]


def validate_row(row):
    if not isinstance(row,list) or len(row)!=4: return ["invalid row"]
    q,o,a,e=row
    return validate_quiz({"id":"-","question":q,"options":o,"answer":a}) + ([] if isinstance(e,str) else ["invalid explanation"])


def save_rows(path, rows):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f:
        json.dump(rows,f,ensure_ascii=False,indent=2)
        f.write("\n")
    os.replace(tmp,path)


def load_json(path, default):
    try:
        with open(path,"r",encoding="utf-8") as f: return json.load(f)
    except (FileNotFoundError,json.JSONDecodeError): return default


def save_json(path,data):
    tmp=path+".tmp"
    with open(tmp,"w",encoding="utf-8") as f: json.dump(data,f,ensure_ascii=False,indent=2); f.write("\n")
    os.replace(tmp,path)


def migrate_metadata(meta):
    if not isinstance(meta,dict): meta={}
    hashes=meta.get("hashes",[])
    if not isinstance(hashes,list): hashes=[]
    return {"version":METADATA_VERSION,"update_offset":meta.get("update_offset",0) if isinstance(meta.get("update_offset",0),int) else 0,"hashes":hashes[-50000:]}
