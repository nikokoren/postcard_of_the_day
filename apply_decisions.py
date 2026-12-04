#!/usr/bin/env python3
"""
Fold a pasted decision block into curation.json.

Reads a comment body on stdin, finds the ```queue block, and merges it.
Everything about this is deliberately suspicious: it is the one path
where text from a comment box becomes what a plugin serves, so it
refuses anything it does not fully understand rather than doing its
best with it.

What it checks, and why each one:

  the block is for this queue      a postcard block must not land in the
                                   maps repo and silently veto by id
  new decisions use current ids    saved decisions may outlive cards in
                                   the pool and can be safely repeated;
                                   a new decision must still name a
                                   current card
  reviewed_to only moves forward   the date is a high-water mark, so a
                                   block from inside a window already
                                   reviewed keeps the later date -- and
                                   its decisions still apply, because a
                                   sliding window means a fresh pass
                                   often sits inside an old one

Decisions are a union with what is already there, never a replacement:
a block carries only the window it covered, and treating it as the whole
truth would drop every earlier decision.

Prints a one-line summary for the workflow to comment back. Exit 1 on a
refusal, with the reason on stderr.
"""
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import review_caption_edits

HERE = os.path.dirname(os.path.abspath(__file__))
CURATION = os.path.join(HERE, "curation.json")
POOL = os.path.join(HERE, "pool.json")
BLOCK = re.compile(r"```queue\s*\n(.*?)\n```", re.S)
KIND = "postcard-of-the-day"


def pool_ids():
    with open(POOL) as fh:
        pool = json.load(fh)
    entries = pool.get("maps") or pool.get("entries") or []
    return {str(e["id"]) for e in entries}


def fail(why):
    sys.stderr.write(why + "\n")
    return 1


def main():
    body = sys.stdin.read()
    found = BLOCK.search(body)
    if not found and not body.lstrip().startswith(("{", "[")):
        return fail("no ```queue block or exported JSON object in the comment")
    try:
        block = json.loads(found.group(1) if found else body.strip())
    except ValueError as e:
        return fail("the queue block is not valid JSON: {}".format(e))

    if not isinstance(block, dict):
        return fail("the queue block must be a JSON object")
    if block.get("queue") != KIND:
        return fail("that block is for {!r}, this repo is {!r}"
                    .format(block.get("queue"), KIND))

    try:
        with open(CURATION) as fh:
            curation = json.load(fh)
    except (OSError, ValueError):
        curation = {}

    before_v = set(str(i) for i in (curation.get("vetoed") or []))
    before_f = set(str(i) for i in (curation.get("untranslate") or []))
    before_s = set(str(i) for i in (curation.get("starred") or []))
    vetoed = [str(i) for i in (block.get("vetoed") or [])]
    starred = [str(i) for i in (block.get("starred") or [])]
    flags = block.get("untranslate") or []
    flag_ids = [str(f.get("id") if isinstance(f, dict) else f) for f in flags]

    new_ids = ((set(vetoed) - before_v)
               | (set(starred) - before_s)
               | (set(flag_ids) - before_f))
    unknown = sorted(new_ids - pool_ids())
    if unknown:
        return fail("{} id(s) are not in the pool, e.g. {}; refusing the "
                    "whole block".format(len(unknown), ", ".join(unknown[:5])))

    # Validate the entire caption batch before votes, flags or captions change.
    corrections_path = Path(HERE) / "corrections.json"
    try:
        edits = block.get("captions", [])
        additions = {}
        if edits:
            pool = json.loads(Path(POOL).read_text())
            entries = {str(e["id"]): e for e in pool.get("maps", pool.get("entries", []))}
            corrections = review_caption_edits.load_corrections(corrections_path)
            additions = review_caption_edits.validate(edits, entries, corrections)
        elif not isinstance(edits, list):
            raise ValueError("captions must be a list")
    except (ValueError, OSError) as error:
        return fail(str(error))

    # How far the review now reaches. This only ever moves forward, but
    # a block that does not move it is still full of decisions: the
    # queue window is a week or a fortnight wide and slides daily, so a
    # pass done today can easily sit inside a window reviewed last week
    # and still be the first look at what the reshuffle put there.
    #
    # This used to refuse such a block outright, which threw away every
    # veto in it to protect a date. The date is the cheap part -- it is
    # a high-water mark, so keeping the later of the two costs nothing
    # and loses nothing.
    was_to = curation.get("reviewed_to") or ""
    now_to = block.get("reviewed_to") or block.get("to") or ""
    reviewed_to = max(was_to, now_to) if (was_to and now_to) else (now_to or was_to)

    after_v = before_v | set(vetoed)
    after_f = before_f | set(flag_ids)
    # A veto outranks a star: the two can only disagree if somebody
    # changed their mind, and the later judgement is the one that says
    # keep it out.
    after_s = (before_s | set(starred)) - after_v

    curation["vetoed"] = sorted(after_v)
    curation["untranslate"] = sorted(after_f)
    curation["starred"] = sorted(after_s)
    if reviewed_to:
        curation["reviewed_to"] = reviewed_to
    with open(CURATION, "w") as fh:
        json.dump({"vetoed": curation["vetoed"],
                   "untranslate": curation["untranslate"],
                   "starred": curation["starred"],
                   "reviewed_to": curation.get("reviewed_to")},
                  fh, indent=1)
        fh.write("\n")

    # The flags are the part a person has to look at later, so they are
    # written out with what they need rather than as bare ids.
    #
    # A flag on something that was never translated carries no separate
    # source -- the caption on the panel is already the archive's own
    # words. Requiring one dropped exactly those, which are the ones
    # most in need of a replacement being written: there is no
    # translation to fall back to, so a flag alone changes nothing a
    # reader sees.
    notes = [f for f in flags if isinstance(f, dict)
             and (f.get("source") or f.get("shown"))]
    if notes:
        path = os.path.join(HERE, "flagged_text.json")
        try:
            with open(path) as fh:
                existing = json.load(fh)
        except (OSError, ValueError):
            existing = []
        seen = {n.get("id") for n in existing}
        existing.extend(n for n in notes if n.get("id") not in seen)
        with open(path, "w") as fh:
            json.dump(existing, fh, indent=1, sort_keys=True)
            fh.write("\n")

    if additions:
        corrections.update(additions)
        corrections_path.write_text(json.dumps(corrections, ensure_ascii=False, indent=1) + "\n")

    # Say plainly whether this pass extended the reviewed window or sat
    # inside it, so a block that looks like it did nothing to the date
    # does not read as a block that did nothing at all.
    reach = curation.get("reviewed_to") or "unchanged"
    if was_to and now_to and now_to < was_to:
        reach = "{} (this pass covered {}, inside what was already reviewed)".format(
            was_to, now_to)
    print("{} vetoed (+{}), {} starred (+{}), {} flagged (+{}), "
          "reviewed through {}".format(
              len(after_v), len(after_v - before_v),
              len(after_s), len(after_s - before_s),
              len(after_f), len(after_f - before_f), reach))
    if additions:
        print("{} owner-written caption(s) saved".format(len(additions)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
