"""The words visitors may leave on the ground.

Messages are built only from these lists, as in the game, so nobody can write
anything else on the profile. The issue form is generated from the same lists:

    python design/soapstone.py      # rewrites .github/ISSUE_TEMPLATE/message.yml
"""
import json
from pathlib import Path

PHRASES = [
    "____ ahead",
    "No ____ ahead",
    "Try ____",
    "Be wary of ____",
    "Praise the ____",
    "Could this be ____?",
    "If only I had ____...",
    "Visions of ____...",
    "Time for ____",
    "Behold, ____!",
    "Seek ____",
    "Still no ____...",
]

WORDS = [
    "coffee", "tests", "documentation", "refactoring", "legacy code", "merge conflict",
    "null", "bug", "deadline", "Friday deploy", "production", "hidden branch",
    "rubber duck", "Stack Overflow", "sleep", "Kotlin", "Java", "TypeScript", "Python",
    "fog gate", "bonfire", "the sun", "friendship", "despair", "victory",
]


def compose(phrase, word):
    text = phrase.replace("____", word)
    return text[0].upper() + text[1:]


def write_template(path):
    q = json.dumps  # JSON strings are valid YAML scalars and quote safely
    lines = [
        "name: Leave a message",
        "description: Write a message on the ground for the next traveller.",
        "title: Message",
        "labels: [message]",
        "body:",
        "  - type: markdown",
        "    attributes:",
        "      value: " + q("Choose a phrase and a word. Your message appears on the profile "
                            "in a minute or two, and this issue closes by itself. "
                            "If you write another one later, it replaces your old one."),
        "  - type: dropdown",
        "    id: phrase",
        "    attributes:",
        "      label: Phrase",
        "      options:",
        *[f"        - {q(p)}" for p in PHRASES],
        "    validations:",
        "      required: true",
        "  - type: dropdown",
        "    id: word",
        "    attributes:",
        "      label: Word",
        "      options:",
        *[f"        - {q(w)}" for w in WORDS],
        "    validations:",
        "      required: true",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    write_template(root / ".github" / "ISSUE_TEMPLATE" / "message.yml")
    print("issue form written")
