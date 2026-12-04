import unittest

from review.reconcile import ArchiveEvidenceError, ArchiveFacts, reconcile_archive
from tests.support import Theater, ids, mixed_case


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.theater = self.enterContext(Theater())

    def test_archive_quiet_interval(self):
        theater = self.theater
        theater.open()
        theater.cue('M')
        displayed = theater.deliver_cue('M')
        theater.report('R')
        acknowledged = theater.deliver_report('R')
        official = theater.archive()
        self.assertEqual(official['archive'], {'desk_cut': 2, 'wing_cut': 2,
                         'displayed': [displayed], 'acknowledged': [acknowledged],
                         'desk_to_wing_inflight': [], 'wing_to_desk_inflight': []})
        self.assertEqual(official['receipt'], {'session': 'S', 'id': 'K', 'desk_cut': 2, 'wing_cut': 2})
        self.assertEqual(theater.history(), official)

    def test_empty_archive_and_unknown_archive(self):
        theater = self.theater
        theater.open()
        self.assertEqual(theater.history(expect=404)['error'], 'unknown_archive')
        theater.post('wing', '/handoff', 404, session='S', id='K')
        result = theater.archive()
        self.assertEqual(result['archive'], {'desk_cut': 0, 'wing_cut': 0, 'displayed': [], 'acknowledged': [],
                                          'desk_to_wing_inflight': [], 'wing_to_desk_inflight': []})
        self.assertEqual(theater.get('desk', '/archives', 404, session='other', id='K')['error'], 'unknown_archive')

    def test_archive_late_first_cue(self):
        theater = self.theater
        pending, official = mixed_case(theater)
        self.assertEqual(pending, {'status': 'pending', 'session': 'S', 'id': 'K', 'label': '中场交班'})
        self.assertEqual(official['status'], 'official')
        self.assertEqual((official['archive']['desk_cut'], official['archive']['wing_cut']), (2, 2))
        self.assertEqual(ids(theater.displays()), ['M0', 'M2'])
        self.assertEqual(ids(theater.acknowledgments()), ['R'])
        self.assertEqual(ids(official['archive']['displayed']), ['M0'])
        self.assertEqual(official['archive']['displayed'][0]['source_seq'], 1)
        self.assertEqual(official['archive']['acknowledged'], [])
        self.assertEqual(official['archive']['desk_to_wing_inflight'], ['M1'])
        self.assertEqual(official['archive']['wing_to_desk_inflight'], ['R'])
        theater.get('desk', '/cue-reply', 404, session='S', id='M0')
        self.assertEqual(theater.get('desk', '/sent-cue', session='S', id='M1')['seq'], 2)
        self.assertEqual(theater.get('desk', '/cue-reply', session='S', id='M2')['seq'], 3)
        theater.deliver_cue('M1')
        self.assertEqual(ids(theater.displays()), ['M0', 'M2', 'M1'])
        self.assertEqual(theater.history(), official)

    def test_archive_reverse_inflight(self):
        theater = self.theater
        theater.open()
        theater.report('DONE')
        done = theater.deliver_report('DONE')
        theater.fault('/handoff', 'block')
        theater.archive(202)
        theater.report('AFTER-CUT')
        late = theater.deliver_report('AFTER-CUT')
        theater.fault('/handoff')
        official = theater.archive()
        archive = official['archive']
        self.assertEqual((archive['desk_cut'], archive['wing_cut']), (1, 2))
        self.assertEqual(archive['acknowledged'], [done])
        self.assertEqual(archive['wing_to_desk_inflight'], ['AFTER-CUT'])
        self.assertEqual(archive['desk_to_wing_inflight'], [])
        self.assertEqual(theater.acknowledgments(), [done, late])
        theater.restart()
        self.assertEqual(theater.deliver_report('AFTER-CUT'), late)
        self.assertEqual(theater.history(), official)

    def test_archive_reopen_and_retry(self):
        theater = self.theater
        theater.open()
        theater.cue('M1')
        theater.report('R1')
        theater.fault('/handoff', 'lose')
        pending = theater.archive(202)
        self.assertEqual(pending['status'], 'pending')
        self.assertNotIn('archive', pending)
        self.assertNotIn('receipt', pending)
        self.assertEqual(theater.history(), pending)
        theater.restart()
        theater.report('R2')
        theater.deliver_report('R1')
        theater.cue('M2', 'B')
        self.assertEqual(theater.history(), pending)
        self.assertEqual(theater.archive(409, label='别的交班')['error'], 'archive_conflict')
        self.assertEqual(theater.archive(409, session='other')['error'], 'archive_conflict')
        official = theater.archive()
        self.assertEqual(official['receipt'], {'session': 'S', 'id': 'K', 'desk_cut': 1, 'wing_cut': 1})
        self.assertEqual(official['archive']['acknowledged'], [])
        self.assertEqual(official['archive']['displayed'], [])
        self.assertEqual(official['archive']['desk_to_wing_inflight'], ['M1'])
        self.assertEqual(official['archive']['wing_to_desk_inflight'], ['R1'])
        theater.deliver_cue('M1')
        theater.deliver_cue('M2')
        theater.deliver_report('R2')
        theater.restart()
        self.assertEqual(ids(theater.displays()), ['M1', 'M2'])
        self.assertEqual(ids(theater.acknowledgments()), ['R1', 'R2'])
        self.assertEqual(theater.archive(), official)
        self.assertEqual(theater.history(), official)
        self.assertEqual(theater.archive(409, label='异参复领')['error'], 'archive_conflict')

    def test_incomplete_or_conflicting_evidence_cannot_reconcile(self):
        m = {'session': 'S', 'kind': 'send', 'id': 'M', 'seq': 1,
             'data': {'cue': 'A', 'text': '准备'}, 'source_seq': None}
        display = {**m, 'kind': 'display', 'source_seq': 1}
        for facts in (ArchiveFacts('S', 1, 1, [m], []),
                      ArchiveFacts('S', 0, 1, [], [display]),
                      ArchiveFacts('S', 1, 1, [m], [{**display, 'source_seq': 2}]),
                      ArchiveFacts('S', 1, 1, [m], [{**display, 'data': {'cue': 'B'}}])):
            with self.subTest(facts=facts):
                with self.assertRaises(ArchiveEvidenceError):
                    reconcile_archive(facts)

    def test_archive_inflight_uses_sender_order_and_separate_directions(self):
        theater = self.theater
        theater.open()
        for original in ('Z', 'A'):
            theater.cue(original)
            theater.report(original)
        official = theater.archive()
        archive = official['archive']
        self.assertEqual(archive['desk_to_wing_inflight'], ['Z', 'A'])
        self.assertEqual(archive['wing_to_desk_inflight'], ['Z', 'A'])
        self.assertEqual(archive['displayed'], [])
        self.assertEqual(archive['acknowledged'], [])
