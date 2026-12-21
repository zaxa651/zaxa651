"""Records a visitor's message from a new issue (run by the Messages workflow).

Reads the GitHub event file, accepts the message only if both choices come from
the lists in soapstone.py, and keeps the newest message per person, twelve at most.
Writes `accepted=true|false` to $GITHUB_OUTPUT for the next steps.

    python design/messages.py "$GITHUB_EVENT_PATH"
"""
import json
import os
import re
import sys
from pathlib import Path

from soapstone import PHRASES, WORDS, compose

DATA = Path(__file__).resolve().parent.parent / "data" / "messages.json"
KEEP = 12


def field(body, label):
    """The answer under `### <label>` in an issue-form body."""
    m = re.search(rf"^###\s*{re.escape(label)}\s*$\s*(.+?)\s*(?=^###|\Z)", body, re.M | re.S)
    return m.group(1).strip() if m else None


def main(event_path):
    issue = json.loads(Path(event_path).read_text(encoding="utf-8"))["issue"]
    body = issue.get("body") or ""
    phrase, word = field(body, "Phrase"), field(body, "Word")
    accepted = phrase in PHRASES and word in WORDS

    if accepted:
        messages = json.loads(DATA.read_text(encoding="utf-8")) if DATA.exists() else []
        login = issue["user"]["login"]
        messages = [m for m in messages if m["author"] != login]
        messages.insert(0, {
            "text": compose(phrase, word),
            "author": login,
            "date": issue["created_at"][:10],
            "issue": issue["number"],
        })
        DATA.parent.mkdir(exist_ok=True)
        DATA.write_text(json.dumps(messages[:KEEP], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"accepted={'true' if accepted else 'false'}\n")
    print("accepted" if accepted else f"rejected: phrase={phrase!r} word={word!r}")


if __name__ == "__main__":
    main(sys.argv[1])
