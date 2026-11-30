#!/usr/bin/env python3
"""Explainable motif preferences learned from explicit stars and vetoes.

No image votes are inferred from text flags, countries, archives, or silence.
The model advises selection without changing pool membership or human votes.
"""
import json
import os
import re
import unicodedata
from functools import lru_cache

HERE = os.path.dirname(os.path.abspath(__file__))
MOTIFS = {
    "map": {
        "panoramas": ("Bird's-eye views and panoramas",
                      r"\b(panorama|panoramic|bird.?s?.?eye|birds eye|aero view|view of (the )?city)\b"),
        "cadastral": ("Cadastral plans and subdivisions",
                      r"\b(plat|plats|subdivision|lots|cadastral|tract)\b"),
        "battlefields": ("Battlefield plans",
                        r"\b(battlefield|gettysburg|antietam)\b"),
    },
    "postcard": {
        "panoramas": ("Panoramic views", r"\b(panorama|panoramic|general view)\b"),
        "landscapes": ("Lakes, mountains and natural landmarks",
                       r"\b(lake|waterfall|falls|national park|mountain (view|landscape)|valley|gorge)\b"),
        "architecture": ("Architectural landmarks",
                         r"\b(tower|castle|palace|cathedral|mosque|gate|market square)\b"),
        "portraits": ("Portrait subjects", r"\b(portret|portretten|ritratto)\b"),
        "formations": ("Military formations",
                       r"\b(truppe|battaglione|reggimento|battalion|infantry)\b"),
    },
}


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold())
                   if not unicodedata.combining(c))


class Preferences:
    def __init__(self, entries, curation, corrections=None):
        self.stars = set(map(str, curation.get("starred") or []))
        self.vetoes = set(map(str, curation.get("vetoed") or []))
        kind = "map" if entries and "s" in entries[0] else "postcard"
        self.patterns = {key: re.compile(pattern) for key, (_, pattern)
                         in MOTIFS[kind].items()}
        self.labels = {key: label for key, (label, _) in MOTIFS[kind].items()}
        self.corrections = corrections or {}
        self.evidence = {key: {"starred": 0, "vetoed": 0, "titles": set()}
                         for key in self.patterns}
        seen = set()
        reviewed = self.stars | self.vetoes
        for entry in entries:
            item = str(entry["id"])
            if item in seen or item not in reviewed:
                continue
            seen.add(item)
            vote = "vetoed" if item in self.vetoes else "starred"
            for key in self.matches(entry):
                row = self.evidence[key]
                row[vote] += 1
                row["titles"].add(normalized(entry.get("t") or ""))
        for row in self.evidence.values():
            yes, no = row["starred"], row["vetoed"]
            total = yes + no
            independent = len(row["titles"]) >= 4
            row["action"] = (
                "avoid" if independent and total >= 10 and no / total >= .9 else
                "highlight" if independent and yes >= 12 and yes / total >= .8 else
                "neutral")

    def matches(self, entry):
        source = entry.get("t") or ""
        fix = self.corrections.get(str(entry["id"])) or {}
        # Only a correction answering this exact source is trusted here.
        english = fix.get("title") if fix.get("was") == source else ""
        text = normalized(source + " " + (english or ""))
        return [key for key, regex in self.patterns.items() if regex.search(text)]

    def advice(self, entry):
        matches = [key for key in self.matches(entry)
                   if self.evidence[key]["action"] != "neutral"]
        # An unwanted motif wins a clash with a generally popular setting.
        matches.sort(key=lambda key: (
            self.evidence[key]["action"] != "avoid",
            -sum(self.evidence[key][vote] for vote in ("starred", "vetoed")), key))
        if not matches:
            return {"action": "neutral", "reason": "", "score": 0}
        key = matches[0]
        row = self.evidence[key]
        yes, no = row["starred"], row["vetoed"]
        return {"action": row["action"], "motif": key,
                "reason": f"{self.labels[key]}: {yes} starred, {no} vetoed",
                "score": yes / (yes + no) if row["action"] == "highlight" else -1}

    def select(self, candidates, stars, vetoes):
        """Skip learned unwanted motifs, without creating a new empty cell.

        Explicit human decisions win. If the existing stand-ins offer no
        acceptable alternative, keep the old fallback; do not invent a
        new pool, reshuffle the rotation, or borrow tomorrow's picture.
        """
        kept = [entry for entry in candidates
                if str(entry["id"]) not in vetoes
                and (str(entry["id"]) in stars
                     or self.advice(entry)["action"] != "avoid")]
        return kept or candidates

    def rank(self, entries):
        # Stable ties preserve the cell's existing rotation order.
        return sorted(entries, key=lambda entry: -self.advice(entry)["score"])


@lru_cache(maxsize=1)
def current():
    def read(name, default):
        try:
            with open(os.path.join(HERE, name)) as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return default
    pool = read("pool.json", {})
    return Preferences(pool.get("maps") or pool.get("entries") or [],
                       read("curation.json", {}), read("corrections.json", {}))


if __name__ == "__main__":
    model = current()
    for key, row in model.evidence.items():
        print(f"{row['action']:9s} {model.labels[key]}: "
              f"{row['starred']} starred, {row['vetoed']} vetoed, "
              f"{len(row['titles'])} distinct reviewed captions")
