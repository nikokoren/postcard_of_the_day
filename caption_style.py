#!/usr/bin/env python3
"""Check new/edited corrections for panel length and basic editorial hygiene."""
import argparse
import json
import re


def problems(title, clean=None, limit=120):
    if not isinstance(title, str) or not title.strip():
        return ["caption must be nonempty text"]
    errors = []
    if len(title) > limit:
        errors.append(f"write a complete caption within {limit} characters")
    if title != re.sub(r"\s+", " ", title).strip():
        errors.append("use one line with single spaces and no outer whitespace")
    words = re.findall(r"[^\W\d_]+", title)
    if len(words) >= 4 and title.isupper():
        errors.append("use sentence case and preserve proper names, not all caps")
    if title.endswith(("…", "...", ":", ";", "/", " -")):
        errors.append("finish the caption instead of leaving a cut-off or catalogue separator")
    if clean is not None and title != clean(title):
        errors.append("remove catalogue punctuation before storing the display caption")
    return errors


def changed_problems(current, base, clean=None, limit=120):
    errors = []
    for item, fix in current.items():
        if fix == base.get(item):
            continue
        if not isinstance(fix, dict):
            errors.append(f"{item}: correction must be an object")
            continue
        for why in problems(fix.get("title"), clean, limit):
            errors.append(f"{item}: {why}")
        if not isinstance(fix.get("note"), str) or not fix["note"].strip():
            errors.append(f"{item}: explain the translation and editorial decision in note")
        if not isinstance(fix.get("was"), str) or not fix["was"]:
            errors.append(f"{item}: record the exact current source caption in was")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True,
                        help="previous corrections JSON; only changed entries are checked")
    parser.add_argument("--current", default="corrections.json")
    args = parser.parse_args()
    with open(args.base) as fh:
        base = json.load(fh)
    with open(args.current) as fh:
        current = json.load(fh)
    import daily
    errors = changed_problems(current, base, daily.clean_catalogue, daily.TITLE_LIMIT)
    for error in errors:
        print("FAIL: " + error)
    if not errors:
        print("ok: new and edited captions meet the panel style checks")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
