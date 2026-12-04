import unittest

from tests.support import Theater, ids


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        self.theater = self.enterContext(Theater())
        self.theater.open()

    def test_display_and_report(self):
        theater = self.theater
        send = theater.cue('M')
        self.assertEqual(theater.get('desk', '/sent-cue', session='S', id='M'), send)
        self.assertEqual(theater.displays(), [])
        display = theater.deliver_cue('M')
        report = theater.report('R')
        self.assertEqual(theater.get('wing', '/sent-report', session='S', id='R'), report)
        self.assertEqual(theater.acknowledgments(), [])
        ack = theater.deliver_report('R')
        self.assertEqual((send['seq'], display['seq'], report['seq'], ack['seq']), (1, 1, 2, 2))
        self.assertEqual((display['source_seq'], ack['source_seq']), (1, 2))
        self.assertEqual(ids(theater.displays(seq='1')), ['M'])
        self.assertEqual(theater.displays(id='M')[0]['text'], '左侧台准备')
        self.assertEqual(theater.acknowledgments(id='R', seq='2'), [ack])
        self.assertEqual(theater.get('wing', '/report-reply', session='S', id='R'), ack)

    def test_local_order_is_shared_by_both_kinds(self):
        theater = self.theater
        first = theater.cue('M1')
        display1 = theater.deliver_cue('M1')
        report = theater.report('R')
        ack = theater.deliver_report('R')
        second = theater.cue('M2', 'B')
        display2 = theater.deliver_cue('M2')
        self.assertEqual([item['seq'] for item in (first, ack, second)], [1, 2, 3])
        self.assertEqual([item['seq'] for item in (display1, report, display2)], [1, 2, 3])
        self.assertEqual([(item['id'], item['seq']) for item in theater.displays()], [('M1', 1), ('M2', 3)])
        self.assertEqual(theater.get('wing', '/sent-report', session='S', id='R')['seq'], 2)

    def test_unsent_origin(self):
        theater = self.theater
        forged = {'session': 'S', 'id': 'U', 'cue': 'A', 'source': 'stage-desk'}
        self.assertEqual(theater.post('wing', '/accept', 422, **forged)['error'], 'invalid_origin')
        theater.cue('U')
        theater.post('wing', '/accept', 422, **{**forged, 'source': 'other-desk'})
        theater.post('wing', '/accept', 422, **{**forged, 'cue': 'B'})
        self.assertEqual(theater.displays(), [])
        self.assertEqual(theater.deliver_cue('U')['seq'], 1)

    def test_report_reference(self):
        theater = self.theater
        error = theater.report('R', 'B', expect=422)
        self.assertEqual(error['error'], 'report_not_allowed')
        theater.get('wing', '/sent-report', 404, session='S', id='R')
        self.assertEqual(theater.report('R')['seq'], 1)
        self.assertEqual(theater.deliver_report('R')['data']['cue'], 'A')

    def test_report_origin(self):
        theater = self.theater
        delivery = {'session': 'S', 'id': 'R', 'report': 'READY', 'cue': 'A', 'source': 'left-wing'}
        self.assertEqual(theater.post('desk', '/acknowledge', 422, **delivery)['error'], 'invalid_origin')
        theater.report('R')
        theater.post('desk', '/acknowledge', 422, **{**delivery, 'source': 'another-wing'})
        self.assertEqual(theater.acknowledgments(), [])
        self.assertEqual(theater.deliver_report('R')['seq'], 1)

    def test_display_reply_loss(self):
        theater = self.theater
        theater.cue('M')
        theater.fault('/accept', 'lose')
        self.assertEqual(theater.deliver_cue('M', 202)['status'], 'unconfirmed')
        theater.get('desk', '/cue-reply', 404, session='S', id='M')
        physically_displayed = theater.displays()
        self.assertEqual([(row['id'], row['seq']) for row in physically_displayed], [('M', 1)])
        theater.restart()
        receipt = theater.deliver_cue('M')
        self.assertEqual((receipt['seq'], receipt['source_seq']), (1, 1))
        self.assertEqual(theater.get('desk', '/cue-reply', session='S', id='M'), receipt)
        self.assertEqual(theater.deliver_cue('M'), receipt)
        changed = theater.post('wing', '/accept', 409, session='S', id='M', cue='B', source='stage-desk')
        self.assertEqual(changed['error'], 'original_conflict')
        self.assertEqual(theater.displays(), physically_displayed)
        self.assertEqual(theater.report('R')['seq'], 2)

    def test_ordinary_replay_and_invalid_requests(self):
        theater = self.theater
        theater.post('desk', '/cues', 404, session='unknown', id='M', cue='A')
        theater.cue('M', 'UNKNOWN', expect=422)
        send = theater.cue('M')
        report = theater.report('R')
        ack = theater.deliver_report('R')
        self.assertEqual(send['seq'], 1)
        self.assertEqual(report['seq'], 1)
        theater.restart()
        self.assertEqual(theater.cue('M'), send)
        self.assertEqual(theater.report('R'), report)
        self.assertEqual(theater.deliver_report('R'), ack)
        theater.cue('M', 'B', expect=409)
        theater.report('R', 'B', expect=409)
        theater.post('desk', '/acknowledge', 409, session='S', id='R', report='READY', cue='B', source='left-wing')
        self.assertEqual(theater.acknowledgments(), [ack])
        self.assertEqual(theater.deliver_cue('M')['seq'], 2)
        self.assertEqual(theater.cue('NEXT')['seq'], 3)
