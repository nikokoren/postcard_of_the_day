"""Star removals, stale reviews and re-starring through the real importer."""
import unittest

from test_apply_decisions import BASE, kind, run


class StarDecisionsTest(unittest.TestCase):
    def apply(self, changes=None, curation=None, **kw):
        block = dict(queue=kind(), **kw)
        if changes is not None:
            block['star_changes'] = changes
        return run(block, curation=curation)

    def change(self, value=False, previous=0, item='b'):
        return {'id': item, 'starred': value, 'previous': previous}

    def test_removal_is_saved_with_a_revision_and_is_safe_to_replay(self):
        rc, output, after, _ = self.apply([self.change()], dict(BASE, starred=['b']))
        self.assertEqual(rc, 0, output)
        self.assertEqual(after['starred'], [])
        self.assertEqual(after['star_revisions'], {'b': 1})
        rc, output, again, _ = self.apply([self.change()], after)
        self.assertEqual(rc, 0, output)
        self.assertEqual(again, after)

    def test_stale_legacy_star_arrays_cannot_restore_an_unstar(self):
        before = dict(BASE, starred=[], star_revisions={'b': 1})
        rc, output, after, _ = self.apply(curation=before, starred=['b', 'c'])
        self.assertEqual(rc, 0, output)
        self.assertEqual(after['starred'], ['c'])
        self.assertEqual(after['star_revisions'], {'b': 1})

    def test_restar_is_explicit_and_a_stale_unstar_cannot_reverse_it(self):
        before = dict(BASE, starred=[], star_revisions={'b': 1})
        rc, output, after, _ = self.apply([self.change(True, 1)], before)
        self.assertEqual(rc, 0, output)
        self.assertEqual(after['starred'], ['b'])
        self.assertEqual(after['star_revisions'], {'b': 2})
        rc, output, unchanged, _ = self.apply([self.change(False, 0)], after, vetoed=['c'])
        self.assertNotEqual(rc, 0)
        self.assertIn('newer decision', output)
        self.assertEqual(unchanged, after)

    def test_explicit_off_on_a_neutral_item_protects_it_from_legacy_replays(self):
        rc, output, after, _ = self.apply([self.change()], BASE)
        self.assertEqual(rc, 0, output)
        self.assertEqual(after['star_revisions'], {'b': 1})
        rc, output, after, _ = self.apply(curation=after, starred=['b'])
        self.assertEqual(after['starred'], [])

    def test_malformed_or_unknown_changes_refuse_the_whole_review(self):
        for changes in ({}, [self.change(item='missing')], [self.change(), self.change()],
                        [self.change(previous=-1)], [self.change(previous=True)],
                        [dict(self.change(), starred='false')], [{'id': 'b', 'starred': False}]):
            rc, output, after, _ = self.apply(changes, BASE, vetoed=['c'])
            self.assertNotEqual(rc, 0, output)
            self.assertEqual(after, BASE)

    def test_an_existing_star_can_be_removed_after_leaving_the_pool(self):
        before = dict(BASE, starred=['removed'])
        rc, output, after, _ = self.apply([self.change(item='removed')], before)
        self.assertEqual(rc, 0, output)
        self.assertEqual(after['starred'], [])

    def test_old_veto_also_records_star_removal(self):
        rc, output, after, _ = self.apply(curation=dict(BASE, starred=['b']), vetoed=['b'])
        self.assertEqual(rc, 0, output)
        self.assertEqual(after['starred'], [])
        self.assertEqual(after['star_revisions'], {'b': 1})


if __name__ == '__main__':
    unittest.main()
