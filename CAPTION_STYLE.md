# Captions for a screen

A text flag requests an editorial rewrite, even when the text is already
English. Translate the meaning, then write a concise caption that belongs on
the panel. Do not merely reproduce the archive's punctuation in English.

- Write one natural English headline led by the place, subject or event
  that distinguishes the card. `Place. Subject` is useful when the source
  identifies both, for example `Chinon. Entrance to the castle`, but is
  not mandatory. Keep a coherent phrase rather than forcing a separator;
  use a subject alone when no place is recorded.
- Use sentence case and normal punctuation, with proper names capitalized.
  Keep building, street, person and business names intact. Use established
  English place names where unambiguous; do not translate a name literally.
- Prefer a complete, specific caption of 60–90 characters; 120 is the
  maximum. Choose the important place and subject instead of truncating a
  translation mid-thought. No ellipsis is needed for an intentionally
  concise caption. Preserve qualifiers needed to distinguish the subject.
- Remove catalogue numbers, series boilerplate, duplicate bilingual text,
  all-caps shouting, trailing catalogue separators, and publisher/imprint
  details that belong in the credit. The year and attribution already have
  their own fields.
- Compare every date in the title with the separate displayed date and the
  catalogue's production/publication year (or range). Remove a date that
  merely repeats when the item was made. A different date usually describes
  the subject, event or historical period: retain it when supported by the
  source. For example, a map published in 1900 showing Europe in 1815 keeps
  `1815`; an ordinary view labelled `Paris, 1900` made in 1900 becomes
  `Paris`. Keep a meaningful event date even when it happens to match the
  production year. A matching number alone is not proof of redundancy.
  Do not remove dates from proper names or erase uncertainty such as `circa`.
  If the date's role is unclear, preserve it and explain the uncertainty in
  the note rather than guessing.
- Do not repeat the place twice or append the country just to fill space.
  A generic `View of` may be omitted; keep meaningful directions or viewpoints.
- Preserve historical names, uncertainty, and what the source actually says.
  Do not invent a location, identify an unnamed sitter, add visual claims
  without looking at the image, or replace an uncertain attribution with a
  confident one. If meaning is unclear, leave that item pending and explain it.
- Image taste is a separate decision: a text flag is not an image veto.
  The dedicated Graz feed intentionally retains source-language captions;
  English editorial corrections apply to the general feed.

Examples (using only the stated source meaning):

| Archive text | Caption |
| --- | --- |
| `Chinon (I.-et-L.) - Entree du Chateau` | `Chinon. Entrance to the castle` |
| `Caire - Ascension de la grande Pyramide` | `Cairo. Climbing the Great Pyramid` |
| `Paris. Avenue de l'Observatoire` | `Paris. Avenue de l'Observatoire` |
| `Brest, La Rade, vue prise du Cours Dajot - The Roadstead view take from public walk Dajot` | `Brest. The roadstead from Cours Dajot` |
| `Corrida de Toros: El Descabello` | `Bullfight. The descabello (finishing thrust)` |

Store each rewrite in `corrections.json`, with `was` copied exactly from the
current pool, a display-ready `title`, and a `note` explaining both the
translation decision and any editorial cleanup. An already-correct name
can remain unchanged with a note recording that judgement.

Run `python3 daily.py --selftest` and `python3 translate.py --selftest`.
Run `python3 caption_style.py --base <previous-corrections.json>` to check
new or changed captions. Existing corrections are not mass-reformatted;
the style gate applies when an entry is added or edited. Mechanical checks
cannot establish translation accuracy or replace editorial judgement.
