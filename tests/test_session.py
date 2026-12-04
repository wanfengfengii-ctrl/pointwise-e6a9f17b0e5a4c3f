import unittest

from tests.support import Theater, sample


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.theater = self.enterContext(Theater())

    def test_issue_frozen_script(self):
        issued = self.theater.open()
        for role in ('desk', 'wing'):
            opened = self.theater.get(role, '/sessions', session='S')
            self.assertTrue(opened['open'])
            self.assertEqual(opened['card'], issued['card'])
            self.assertEqual(opened['revision'], issued['revision'])
            self.assertEqual(set(opened['loaded']), {'desk', 'wing'})
        self.assertEqual(issued['card']['draft'], 'matinee-v1')
        self.assertEqual(issued['card']['references'], sample()['draft']['references'])

    def test_issue_uses_requested_frozen_revision(self):
        data = sample()
        self.theater.post('desk', '/drafts', **data['draft'])
        other = sample()['draft']
        other['draft'] = 'matinee-v2'
        other['cues'][0]['text'] = '另一稿的左侧台提示'
        other['references'][0]['cue'] = 'B'
        self.theater.post('desk', '/drafts', **other)
        issued = self.theater.open()
        self.assertEqual(issued['card']['cues'], data['draft']['cues'])
        self.assertEqual(issued['card']['references'], data['draft']['references'])
        self.theater.post('desk', '/sessions', 409, **{**data['session'], 'draft': other['draft']})
        self.assertEqual(self.theater.cue('M')['data']['text'], '左侧台准备')
        self.assertEqual(self.theater.deliver_cue('M')['data']['text'], '左侧台准备')

    def test_endpoint_binding(self):
        issued = self.theater.issue()
        revision = issued['revision']
        self.theater.post('desk', '/open', 409, session='S')
        self.theater.cue('M', expect=409)
        self.theater.post('desk', '/load', 409, session='S', endpoint='left-wing', revision=revision)
        self.theater.post('wing', '/load', 409, session='S', endpoint='left-wing', revision='other')
        self.theater.get('wing', '/sessions', 404, session='S')
        self.theater.post('wing', '/load', session='S', endpoint='left-wing', revision=revision)
        self.theater.post('wing', '/open', 409, session='S')
        self.theater.post('desk', '/open', 409, session='S')
        status = self.theater.get('desk', '/sessions', session='S')
        self.assertFalse(status['open'])
        self.assertEqual(status['loaded'], {})
        self.theater.open()

    def test_reopen_catalog(self):
        self.theater.open()
        before = {role: self.theater.get(role, '/sessions', session='S') for role in ('desk', 'wing')}
        self.theater.restart()
        self.assertEqual(self.theater.get('desk', '/drafts', draft='matinee-v1'), sample()['draft'])
        for role in before:
            self.assertEqual(self.theater.get(role, '/sessions', session='S'), before[role])
            self.assertEqual(self.theater.post(role, '/open', session='S'), before[role])
        self.assertEqual(self.theater.cue('AFTER')['seq'], 1)
        self.assertEqual(self.theater.deliver_cue('AFTER')['seq'], 1)

    def test_reject_missing_cue_reference(self):
        submitted = sample()
        submitted['draft']['references'][0]['cue'] = 'MISSING'
        error = self.theater.post('desk', '/drafts', 422, **submitted['draft'])
        self.assertEqual(error['error'], 'invalid_reference')
        self.theater.post('desk', '/sessions', 404, **submitted['session'])
        self.theater.get('desk', '/sessions', 404, session='S')

    def test_duplicate_cue_leaves_prior_records(self):
        self.theater.open()
        draft = sample()['draft']
        draft['cues'].append(draft['cues'][0])
        self.assertEqual(self.theater.post('desk', '/drafts', 422, **draft)['error'], 'duplicate_cue')
        self.assertEqual(self.theater.get('desk', '/drafts', draft='matinee-v1'), sample()['draft'])
        self.assertTrue(self.theater.get('desk', '/sessions', session='S')['open'])

    def test_reference_resolves_only_inside_the_same_draft(self):
        self.theater.open()
        draft = sample()['draft']
        draft['draft'] = 'draft-B'
        draft['cues'] = draft['cues'][1:]
        self.assertEqual(self.theater.post('desk', '/drafts', 422, **draft)['error'], 'invalid_reference')
        self.theater.post('desk', '/sessions', 404, session='SECOND', draft='draft-B',
                          bindings=sample()['session']['bindings'])
        draft['cues'].append({'id': 'A', 'kind': 'cue', 'text': '第二稿也定义 A'})
        self.assertEqual(self.theater.post('desk', '/drafts', **draft)['draft'], 'draft-B')
        second = self.theater.post('desk', '/sessions', session='SECOND', draft='draft-B',
                                   bindings=sample()['session']['bindings'])
        self.assertEqual(second['card']['cues'][-1]['text'], '第二稿也定义 A')
