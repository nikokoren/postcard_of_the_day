"""Only newly written corrections are subject to the editorial gate."""
import unittest
from caption_style import changed_problems, problems


class CaptionStyleTest(unittest.TestCase):
    def test_names_and_short_complete_captions_are_valid(self):
        for title in ["Paris. Avenue de l'Observatoire", "Geneva", "Kronstadt (Brașov)"]:
            self.assertEqual(problems(title), [])

    def test_catalogue_style_and_truncated_translations_fail(self):
        for title in ["TITLE IN ALL CAPITAL LETTERS", "A caption\nwith a newline",
                      " A caption", "A  caption", "A caption…", "x" * 121]:
            self.assertTrue(problems(title), title)

    def test_old_long_caption_is_grandfathered_but_new_one_is_not(self):
        old = {"old": {"title": "x" * 200, "note": "old", "was": "source"}}
        self.assertEqual(changed_problems(old, old), [])
        self.assertTrue(changed_problems({**old, "new": old["old"]}, old))

    def test_edits_to_existing_corrections_are_checked(self):
        fix = {"title": "Place. Subject", "note": "Translated and edited", "was": "source"}
        self.assertEqual(changed_problems({"one": fix}, {}), [])
        self.assertTrue(changed_problems({"one": {**fix, "note": ""}}, {"one": fix}))


if __name__ == "__main__":
    unittest.main()
