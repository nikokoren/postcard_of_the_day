"""Regressions for learned recommendations and their selection integration."""
import unittest
from datetime import date
from unittest.mock import patch

import daily
import review_preferences as preferences


def card(item, title, kind="postcard"):
    return {"id": str(item), "t": title, **({"s": "scan"} if kind == "map" else {})}


class PreferencesTest(unittest.TestCase):
    def model(self, title="Infantry formation", kind="postcard", votes=10):
        entries = [card(i, f"{title} number {i}", kind) for i in range(votes)]
        return preferences.Preferences(entries, {"vetoed": [e["id"] for e in entries]})

    def test_requires_enough_explicit_reviews(self):
        entry = card("new", "Infantry formation")
        self.assertEqual(self.model(votes=9).advice(entry)["action"], "neutral")
        self.assertEqual(self.model().advice(entry)["action"], "avoid")

    def test_duplicate_pool_rows_do_not_multiply_votes(self):
        entry = card("one", "Infantry formation")
        model = preferences.Preferences([entry] * 20, {"vetoed": ["one"]})
        self.assertEqual(model.advice(entry)["action"], "neutral")

    def test_repeated_caption_does_not_create_independent_evidence(self):
        entries = [card(i, "Infantry formation") for i in range(20)]
        model = preferences.Preferences(entries, {"vetoed": [e["id"] for e in entries]})
        self.assertEqual(model.advice(entries[0])["action"], "neutral")

    def test_text_flags_and_unreviewed_items_are_not_image_votes(self):
        entries = [card(i, f"Infantry formation number {i}") for i in range(20)]
        model = preferences.Preferences(entries, {"untranslate": [e["id"] for e in entries]})
        self.assertEqual(model.advice(entries[0])["action"], "neutral")

    def test_no_country_or_archive_inference(self):
        model = self.model()
        entry = card("new", "Street scene")
        entry.update(cn="Infantry", col="Infantry", src="Infantry")
        self.assertEqual(model.advice(entry)["action"], "neutral")

    def test_human_star_overrides_inferred_avoidance(self):
        model = self.model()
        unwanted, other = card("new", "Infantry formation"), card("other", "Harbour")
        self.assertEqual(model.select([unwanted, other], set(), set()), [other])
        self.assertEqual(model.select([unwanted, other], {"new"}, set()), [unwanted, other])
        self.assertEqual(model.select([unwanted, other], {"new"}, {"new"}), [other])

    def test_no_empty_cell_or_mutated_rotation(self):
        model = self.model()
        original = [card("new", "Infantry formation")]
        self.assertEqual(model.select(original, set(), set()), original)
        self.assertEqual(model.select([], set(), set()), [])

    def test_review_queue_omits_consistently_unwanted_motifs(self):
        model = self.model()
        unwanted, other = card("new", "Infantry formation"), card("other", "Harbour")
        self.assertEqual(model.for_review([unwanted, other]), [other])
        self.assertEqual(model.for_review([unwanted]), [])

    def test_map_motifs_are_trained_separately(self):
        model = self.model("Cadastral plat", "map")
        self.assertEqual(model.advice(card("new", "Cadastral plat"))["action"], "avoid")
        self.assertEqual(model.advice(card("new", "Infantry formation"))["action"], "neutral")

    def test_highlight_rank_and_evidence(self):
        entries = [card(i, f"Lake number {i}") for i in range(12)]
        others = [card(f"other-{i}", f"Street scene {i}") for i in range(12)]
        model = preferences.Preferences(entries + others, {
            "starred": [e["id"] for e in entries],
            "vetoed": [e["id"] for e in others]})
        neutral, first, second = card("n", "Harbour"), card("a", "Lake A"), card("b", "Lake B")
        self.assertEqual(model.rank([neutral, first, second]), [first, second, neutral])
        self.assertIn("12 starred, 0 vetoed", model.advice(first)["reason"])

    def test_highlight_score_compares_with_overall_review_rate(self):
        liked = [card(f"l{i}", f"Lake number {i}") for i in range(8)]
        disliked = [card(f"d{i}", f"Lake scene {i}") for i in range(2)]
        elsewhere = [card(f"e{i}", f"Street scene {i}") for i in range(90)]
        model = preferences.Preferences(liked + disliked + elsewhere, {
            "starred": [e["id"] for e in liked + elsewhere],
            "vetoed": [e["id"] for e in disliked]})
        # 8/10 is not a highlight when the overall star rate is 98/100.
        advice = model.advice(card("new", "Lake view"))
        self.assertEqual(advice["action"], "neutral")
        self.assertLess(advice["score"], 0)
        expected = (8 + 20 * .98) / 30 - .98
        self.assertAlmostEqual(advice["score"], expected)

    def test_stale_correction_is_not_training_input(self):
        entries = [card(i, f"Subject {i}") for i in range(10)]
        fixes = {e["id"]: {"was": "old text", "title": "Infantry formation"} for e in entries}
        model = preferences.Preferences(entries, {"vetoed": [e["id"] for e in entries]}, fixes)
        self.assertEqual(model.advice(card("new", "Infantry formation"))["action"], "neutral")

    def test_actual_picker_skips_learned_motif_but_keeps_a_star(self):
        is_map = hasattr(daily, "maps_for")
        kind, title = ("map", "Cadastral plat") if is_map else ("postcard", "Infantry formation")
        model = self.model(title, kind)
        unwanted, other = card("new", title), card("other", "Harbour")
        key = "all" if is_map else "all__all__all"
        with patch.object(preferences, "current", return_value=model), \
                patch.object(daily, "candidates_for", return_value=[unwanted, other]), \
                patch.object(daily, "held_back", return_value=False), \
                patch.object(daily, "vetoed", return_value=set()), \
                patch.object(daily, "starred", return_value=set()):
            self.assertEqual(daily.pick([], key, date(2026, 11, 30), False)[0], other)
            with patch.object(daily, "starred", return_value={"new"}):
                self.assertEqual(daily.pick([], key, date(2026, 11, 30), False)[0], unwanted)


if __name__ == "__main__":
    unittest.main()
