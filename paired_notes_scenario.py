import argparse
from contextlib import ExitStack
from http.client import HTTPException
from types import SimpleNamespace

from desk.http import serve_desk
from protocol import Offline, base_url, encode, http_request, server_for
from tests.support import ADDRESS, Relay, Theater, ids, run_server
from wing.http import serve_wing


class SwitchableRelay(Relay):
    def route(self, method, path, query, body):
        if self.server.app.blocked:
            return 503, {'error': 'link_blocked', 'detail': 'peer link is blocked'}
        return super().route(method, path, query, body)


class PairedTheater(Theater):
    def restart(self):
        self.servers.close()
        with ExitStack() as startup:
            self.links = {role: SimpleNamespace(target=None, modes={}, blocked=False)
                          for role in ('desk', 'wing')}
            relays = {role: startup.enter_context(server_for(SwitchableRelay, link, ADDRESS))
                      for role, link in self.links.items()}
            desk = startup.enter_context(serve_desk(self.root / 'desk.sqlite', ADDRESS, base_url(relays['wing'])))
            wing = startup.enter_context(serve_wing(self.root / 'wing.sqlite', ADDRESS, base_url(relays['desk'])))
            self.urls = {'desk': base_url(desk), 'wing': base_url(wing)}
            for role, link in self.links.items():
                link.target = self.urls[role]
            for server in (*relays.values(), desk, wing):
                run_server(startup, server)
            self.servers = startup.pop_all()

    def isolate(self):
        for link in self.links.values():
            link.blocked = True

    def lose_success(self, role, path, body):
        relay = SimpleNamespace(target=self.urls[role], modes={('POST', path): 'lose'})
        with ExitStack() as stack:
            server = stack.enter_context(server_for(Relay, relay, ADDRESS))
            run_server(stack, server)
            try:
                observed = http_request(base_url(server), 'POST', path, body=body)
            except (Offline, HTTPException):
                return
            raise AssertionError(('expected dropped success reply', observed))


def require(condition, observed):
    if not condition:
        raise AssertionError(observed)


def prepare(theater):
    theater.open()
    for original in ('A1', 'A2'):
        theater.cue(original)
        theater.deliver_cue(original)
    rows = theater.displays()
    require(ids(rows) == ['A1', 'A2'] and rows[0]['text'] == rows[1]['text'], rows)
    first, second = ({'id': row['id'], 'seq': row['seq']} for row in rows)
    theater.cue('X')
    theater.cue('U')
    theater.report('Y')
    theater.report('Z')
    return {'session': 'S', 'id': 'N', 'cues': [{'id': 'X', 'evidence': [first, second]}],
            'reports': [{'id': 'Y', 'evidence': [first]}, {'id': 'Z', 'evidence': [second]}]}


def ordinary_display(theater, status):
    return theater.post('wing', '/accept', status, session='S', id='X', cue='A', source='stage-desk')


def ordinary_ack(theater, original, status):
    return theater.post('desk', '/acknowledge', status, session='S', id=original, report='READY',
                        cue='A', source='left-wing')


def check_baseline():
    with PairedTheater() as theater:
        request = prepare(theater)
        theater.isolate()
        ordinary_display(theater, 503)
        ordinary_ack(theater, 'Y', 503)
        require(ids(theater.displays()) == ['A1', 'A2'] and not theater.acknowledgments(), 'offline effects')
        theater.restart()
        theater.deliver_cue('X')
        for original in ('Y', 'Z'):
            theater.deliver_report(original)
        actual = {'displays': ids(theater.displays()), 'acks': ids(theater.acknowledgments())}
        require(actual == {'displays': ['A1', 'A2', 'X'], 'acks': ['Y', 'Z']}, actual)
        print(encode({'candidates': request, 'ordinary_offline_status': [503, 503], 'after_reconnect': actual}))


def check_choice(choice, lost_role):
    with PairedTheater() as theater:
        request = prepare(theater)
        identity = {'session': request['session'], 'id': request['id']}
        if lost_role == 'wing':
            theater.isolate()
            theater.post('desk', '/paired-notes', 202, **request)
            theater.restart()
            theater.lose_success('desk', '/paired-notes', request)
            theater.restart()
        ready = theater.post('desk', '/paired-notes', **request)
        require(ready['status'] == 'ready', ready)
        ordinary_display(theater, 409)
        for original in ('Y', 'Z'):
            ordinary_ack(theater, original, 409)
        theater.deliver_cue('U')
        theater.post('desk', '/paired-notes/seal', 202, **identity)
        requests = {'wing': dict(identity, choice='X', ready=ready['ready']),
                    'desk': dict(identity, choice=choice, ready=ready['ready'])}
        theater.isolate()
        theater.lose_success(lost_role, '/paired-notes/take', requests[lost_role])
        other_role = 'desk' if lost_role == 'wing' else 'wing'
        first = theater.post(other_role, '/paired-notes/take', **requests[other_role])
        live = {'displays': ids(theater.displays()), 'acks': ids(theater.acknowledgments())}
        require(live == {'displays': ['A1', 'A2', 'U', 'X'], 'acks': [choice]}, live)
        theater.restart()
        theater.isolate()
        receipts = {role: theater.post(role, '/paired-notes/take', **body) for role, body in requests.items()}
        require(receipts[other_role] == first, receipts)
        theater.post('desk', '/paired-notes/take', 409, **dict(requests['desk'], choice='Z' if choice == 'Y' else 'Y'))
        theater.restart()
        sealed = theater.post('desk', '/paired-notes/seal', **identity)
        evidence = request['cues'][0]['evidence']
        expected = {'display': evidence[1 if choice == 'Y' else 0], 'ack': evidence[0 if choice == 'Y' else 1]}
        require(sealed['status'] == 'official' and sealed['evidence'] == expected, sealed)
        require((sealed['display'], sealed['ack']) == (receipts['wing'], receipts['desk']), sealed)
        archive = theater.archive()['archive']
        require(ids(archive['displayed']) == live['displays'] and ids(archive['acknowledged']) == live['acks'], archive)
        other = 'Z' if choice == 'Y' else 'Y'
        require(archive['wing_to_desk_inflight'] == [other], archive)
        theater.restart()
        require(theater.get('desk', '/paired-notes', **identity) == sealed, sealed)
        require(theater.post('desk', '/paired-notes/seal', **identity) == sealed, sealed)
        print(encode(sealed))


def check_refusals():
    for reason in ('no_pair', 'already_displayed', 'already_acknowledged'):
        with PairedTheater() as theater:
            request = prepare(theater)
            if reason == 'no_pair':
                request['cues'][0]['evidence'].pop()
            if reason == 'already_displayed':
                theater.deliver_cue('X')
            if reason == 'already_acknowledged':
                theater.deliver_report('Y')
            theater.post('desk', '/paired-notes', 409, **request)
            theater.deliver_cue('X')
            theater.deliver_report('Z')
            actual = {'displays': ids(theater.displays()), 'acks': ids(theater.acknowledgments())}
            expected = {'displays': ['A1', 'A2', 'X'],
                        'acks': ['Y', 'Z'] if reason == 'already_acknowledged' else ['Z']}
            require(actual == expected, actual)
            print(encode({'reason': reason, **actual}))


def main():
    parser = argparse.ArgumentParser(description='Run the paired-notes rehearsal scenario')
    parser.add_argument('--feature', action='store_true')
    if parser.parse_args().feature:
        check_choice('Y', 'wing')
        check_choice('Z', 'desk')
        check_refusals()
    else:
        check_baseline()


if __name__ == '__main__':
    main()
