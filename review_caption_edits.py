"""Validate owner-written captions before any review decisions are saved."""
import json
import re


def load_corrections(path):
    if not path.exists():
        return {}
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError("corrections.json must be an object")
    return value


def validate(edits, entries, corrections):
    """Return corrections; stale pages fail as a whole, retries are idempotent."""
    if not isinstance(edits, list):
        raise ValueError("captions must be a list")
    result, seen = {}, set()
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {"id", "was", "title", "previous"}:
            raise ValueError("each caption needs id, was, title and previous")
        item, source, title = edit["id"], edit["was"], edit["title"]
        if not all(isinstance(value, str) for value in (item, source, title)):
            raise ValueError("caption id, was and title must be text")
        if item in seen:
            raise ValueError("duplicate caption id")
        seen.add(item)
        if item not in entries or source != entries[item].get("t", ""):
            raise ValueError(f"caption {item}: archive text changed or item left the pool; refresh the page")
        # Human authors control their wording. Enforce display safety and size,
        # without requiring an English sentence or rewriting their punctuation.
        if (not title.strip() or len(title) > 120 or title != title.strip()
                or re.search(r"[<>\x00-\x1f\x7f]", title)):
            raise ValueError(f"caption {item}: use 1–120 characters of plain, single-line text")
        previous = edit["previous"]
        if previous is not None and not isinstance(previous, dict):
            raise ValueError("previous caption must be an object or null")
        current = corrections.get(item)
        if current and current.get("was") == source and current.get("title") == title:
            continue  # Replaying a saved comment does not overwrite its note.
        if current != previous:
            raise ValueError(f"caption {item}: a newer rewrite was saved; refresh the page before editing again")
        result[item] = {"was": source, "title": title,
                        "note": "Caption edited by the owner on the review page."}
    return result
