#!/usr/bin/env python3
"""
Render HTML from the existing review.json and curate.json snapshots.
Use `python3 rebuild_reviews.py` to refresh those snapshots from current
curation and corrections before drawing the pages.

Written into docs/ so GitHub Pages serves it, which is what lets the
reminder link to something current: the page is a snapshot of a window
that moves every day, and one rebuilt only when somebody remembers to
ask is always the wrong fortnight.

Tiles are linked, not embedded, and the reader's browser fetches them
straight from the archive.

They used to be downloaded here and inlined as data URIs, on the grounds
that a static host has no image service behind it and the archives would
refuse a cross-origin fetch. The second half was simply wrong -- all
four send Access-Control-Allow-Origin: *, and a plain <img> needs no
such permission in the first place -- and the first half cost more than
it bought. Building the page meant several hundred image downloads in a
burst, and the Library of Congress throttles exactly that: built on a
runner it returned 33 of 452 tiles while the other three archives
returned every one, so two thirds of the page came out blank. Run from a
laptop the same code got all of them, which is why the retries that were
meant to fix it looked like they had.

Linking moves the fetch to a browser on an ordinary connection asking
for one picture at a time, which is the request these archives are built
to serve. It also takes the page from seven megabytes to a couple of
hundred kilobytes, so it opens on a phone, and stops a multi-megabyte
binary being committed to the repository every morning.

Decisions can be submitted directly to the standing GitHub issue after an
owner connects their browser. The submission code is embedded in both static
pages; credentials are supplied by the owner and are never part of generated
page data. Copy/export remains available as a backup.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REVIEW = os.path.join(HERE, "review.json")
CURATE = os.path.join(HERE, "curate.json")
CURATION = os.path.join(HERE, "curation.json")
OUT_DIR = os.path.join(HERE, "docs")

KIND = {
    "map-of-the-day": dict(
        title="Map Queue", noun="map", nouns="maps",
        measure="B/kpx", repo="map_of_the_day",
        sort_label="Thinnest ink", near_label="Only near the bar",
        # What a selection is called here. The two recipes divide their
        # pools differently -- maps by theme and era, postcards also by
        # orientation and region -- and one page draws both, so the word
        # comes from the kind rather than being written into the shell.
        unit="topic", units="topics", curate_title="Curate by Topic"),
    "postcard-of-the-day": dict(
        title="Postcard Queue", noun="card", nouns="cards",
        measure="detail", repo="postcard_of_the_day",
        sort_label="Least detail", near_label="Only the mushiest",
        unit="cell", units="cells", curate_title="Curate by Cell"),
}


def embedded_json(value):
    """Keep catalogue text inside the JSON script, never executable HTML."""
    return json.dumps(value, separators=(",", ":")).replace("<", "\\u003c").replace(
        ">", "\\u003e").replace("&", "\\u0026")


def render_shell(shell, payload):
    with open(os.path.join(HERE, "review_handover.js")) as source:
        handover = source.read()
    with open(os.path.join(HERE, "review_caption_editor.js")) as source:
        editor = source.read()
    with open(os.path.join(HERE, "review_stars.js")) as source:
        stars = source.read()
    return shell.replace("__HANDOVER_JS__", handover + "\n" + editor + "\n" + stars).replace("__DATA__", payload)


def caption_corrections():
    """Acknowledge saved drafts even when their card is on the other page."""
    with open(os.path.join(HERE, "corrections.json")) as source:
        fixes = json.load(source)
    return {item: {"was": fix.get("was"), "title": fix.get("title")}
            for item, fix in fixes.items()}


def caption_sources(items):
    """Exact archive source and correction version for optimistic manual edits."""
    from pathlib import Path
    pool = json.loads((Path(HERE) / "pool.json").read_text())
    corrections = json.loads((Path(HERE) / "corrections.json").read_text())
    ids = {str(item["id"]) for item in items}
    return {str(entry["id"]): {"was": entry.get("t", ""),
            "previous": corrections.get(str(entry["id"])),
            "year": str(entry.get("y") or "")}
            for entry in pool.get("maps", pool.get("entries", []))
            if str(entry["id"]) in ids}


def seen_before():
    """Ids the last built page already showed, so a repeat pass opens on
    what has changed rather than on 600 items already looked at."""
    try:
        with open(os.path.join(OUT_DIR, "seen.json")) as fh:
            return set(json.load(fh))
    except (OSError, ValueError):
        return set()


def draw_curate(curation, kind):
    """
    The by-cell page, beside the dated one.

    Its own page rather than a mode on the review page because the two
    answer different questions and are built by different steps: the
    review queue is a week of the schedule and goes stale daily, this is
    a working set of cells and only moves when a cell switches over.
    Written only if curate.json exists, so a repository that has not
    run the step yet is not a failure.
    """
    try:
        with open(CURATE) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return
    data = dict(data)
    # The decisions already handed over, so the page can leave out what
    # was judged in an earlier pass instead of asking again.
    data["starred"] = sorted(curation.get("starred") or [])
    data["star_revisions"] = curation.get("star_revisions") or {}
    data["vetoed"] = sorted(curation.get("vetoed") or [])
    data["labels"] = kind
    data["caption_sources"] = caption_sources(data.get("items") or [])
    data["caption_corrections"] = caption_corrections()
    try:
        with open(os.path.join(HERE, "curate_page.html")) as fh:
            shell = fh.read()
    except OSError:
        sys.stderr.write("no curate_page.html, skipping the by-cell page\n")
        return
    data["reviewed_to"] = curation.get("reviewed_to") or ""
    payload = embedded_json(data)
    out = os.path.join(OUT_DIR, "curate.html")
    with open(out, "w") as fh:
        fh.write(render_shell(shell, payload))
    sys.stderr.write("{} {} across {} {} -> {}, {}KB\n".format(
        len(data.get("items") or []), kind.get("nouns", "items"),
        len(data.get("cells") or []), kind.get("units", "cells"),
        os.path.relpath(out, os.getcwd()),
        os.path.getsize(out) // 1024))


def main():
    with open(REVIEW) as fh:
        review = json.load(fh)
    try:
        with open(CURATION) as fh:
            curation = json.load(fh)
    except (OSError, ValueError):
        curation = {}

    kind = KIND.get(review.get("kind"))
    if not kind:
        sys.stderr.write("review.json has no kind I know how to draw\n")
        return 1

    items = review.get("items") or []
    previous = seen_before()

    # A row with no image URL is a scan the archive never gave us a
    # thumbnail for. It still gets a tile with its title and can still be
    # vetoed; it is only worth a word if there are many of them, which
    # would mean the queue was built wrong rather than the page drawn
    # wrong.
    got = sum(1 for i in items if i.get("thumb"))
    missing = len(items) - got
    if missing > len(items) * 0.05:
        sys.stderr.write(
            "WARNING: {} of {} rows carry no image URL at all; that is the "
            "queue missing them, not the page.\n".format(missing, len(items)))
    slim = [{
        "id": i["id"],
        "t": i.get("title") or "",
        "y": str(i.get("year") or i.get("date") or ""),
        "b": i.get("byline") or i.get("place") or "",
        "d": i.get("density") if "density" in i else i.get("score"),
        "src": i.get("source") or "",
        "lang": i.get("lang") or "",
        # A flag's own state. Without these a card already rewritten
        # looks exactly like one still waiting, which is how the same
        # caption got flagged round after round.
        "fx": bool(i.get("fixed")),
        "sx": bool(i.get("stale")),
        "w": (i.get("when") or [])[:3],
        "n": len(i.get("when") or []),
        "new": i["id"] not in previous,
        "img": i.get("thumb") or "",
        # The scan at its own size, and what that size is. For printing:
        # a card the archive holds at 1650x1070 is a 14x9cm print and no
        # bigger, which is worth knowing before downloading it.
        "full": i.get("master") or "",
        "px": i.get("pixels") or None,
    } for i in items]

    payload = embedded_json({
        "kind": review.get("kind"),
        "reviewed_to": curation.get("reviewed_to") or "",
        "from": review.get("from"), "to": review.get("to"),
        "generated": review.get("generated"),
        "anyold": bool(previous),
        "vetoed": sorted(curation.get("vetoed") or []),
        "flagged": sorted(curation.get("untranslate") or []),
        "starred": sorted(curation.get("starred") or []),
        "star_revisions": curation.get("star_revisions") or {},
        "progress": review.get("progress") or {},
        "star_min": review.get("star_min") or 0,
        "labels": kind,
        "items": slim,
        "caption_sources": caption_sources(items),
        "caption_corrections": caption_corrections(),
    })

    with open(os.path.join(HERE, "review_page.html")) as fh:
        shell = fh.read()

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "index.html"), "w") as fh:
        fh.write(render_shell(shell, payload))
    with open(os.path.join(OUT_DIR, "seen.json"), "w") as fh:
        json.dump(sorted(i["id"] for i in items), fh)
    with open(os.path.join(OUT_DIR, ".nojekyll"), "w") as fh:
        fh.write("")

    draw_curate(curation, kind)

    size = os.path.getsize(os.path.join(OUT_DIR, "index.html"))
    sys.stderr.write(
        "{} {} ({} with a tile, {} new) -> docs/index.html, {:.0f}KB\n".format(
            len(slim), kind["nouns"], got,
            sum(1 for i in slim if i["new"]), size / 1024.0))
    if size > 60 * 1024 * 1024:
        sys.stderr.write("page is too large for a static host; refusing\n")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
