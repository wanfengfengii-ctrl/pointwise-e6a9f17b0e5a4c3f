import json
import threading
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from desk.http import serve_desk
from protocol import JsonHandler, base_url, http_request, server_for
from wing.http import serve_wing


SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'rehearsal.json'
ADDRESS = ('127.0.0.1', 0)


def sample():
    return json.loads(SAMPLE.read_text(encoding='utf-8'))


class Relay(JsonHandler):
    def route(self, method, path, query, body):
        app = self.server.app
        mode = app.modes.get((method, path))
        if mode == 'block':
            return 503, {'error': 'link_blocked', 'detail': 'request held before forwarding'}
        status, result = http_request(app.target, method, path, query=query, body=body)
        self.drop_reply = mode == 'lose' and status == 200
        return status, result

    def send_json(self, status, result):
        if getattr(self, 'drop_reply', False):
            self.close_connection = True
        else:
            super().send_json(status, result)


def run_server(stack, server):
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()
    stack.callback(stop_server, server, thread)


def stop_server(server, thread):
    server.shutdown()
    thread.join()
    server.server_close()


class Theater:
    def __enter__(self):
        self.temp = TemporaryDirectory(prefix='rehearsal-')
        self.root = Path(self.temp.name)
        self.servers = ExitStack()
        try:
            self.restart()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *error):
        try:
            self.servers.close()
        finally:
            self.temp.cleanup()

    def restart(self):
        self.servers.close()
        self.relay = SimpleNamespace(target=None, modes={})
        with ExitStack() as startup:
            relay = startup.enter_context(server_for(Relay, self.relay, ADDRESS))
            desk = startup.enter_context(serve_desk(self.root / 'desk.sqlite', ADDRESS, base_url(relay)))
            wing = startup.enter_context(serve_wing(self.root / 'wing.sqlite', ADDRESS, base_url(desk)))
            self.relay.target = base_url(wing)
            self.urls = {'desk': base_url(desk), 'wing': base_url(wing)}
            for server in (relay, desk, wing):
                run_server(startup, server)
            self.servers = startup.pop_all()

    def fault(self, path, mode=None):
        key = ('POST', path)
        if mode is None:
            self.relay.modes.pop(key, None)
        else:
            self.relay.modes[key] = mode

    def call(self, role, method, path, *, expect=200, query=None, body=None):
        status, value = http_request(self.urls[role], method, path, query=query, body=body)
        if status != expect:
            raise AssertionError(f'{role} {method} {path}: expected HTTP {expect}, got {status}: {value}')
        return value

    def post(self, role, path, expect=200, **body):
        return self.call(role, 'POST', path, expect=expect, body=body)

    def get(self, role, path, expect=200, **query):
        return self.call(role, 'GET', path, expect=expect, query=query)

    def issue(self):
        data = sample()
        self.post('desk', '/drafts', **data['draft'])
        return self.post('desk', '/sessions', **data['session'])

    def open(self):
        issued = self.issue()
        for role, binding in issued['card']['bindings'].items():
            self.post(role, '/load', session='S', endpoint=binding, revision=issued['revision'])
        for role in ('desk', 'wing'):
            self.post(role, '/open', session='S')
        return issued

    def cue(self, original, cue='A', expect=200):
        return self.post('desk', '/cues', expect, session='S', id=original, cue=cue)

    def report(self, original, cue='A', expect=200):
        return self.post('wing', '/reports', expect, session='S', id=original, report='READY', cue=cue)

    def deliver_cue(self, original, expect=200):
        return self.post('desk', '/deliver-cue', expect, session='S', id=original)

    def deliver_report(self, original, expect=200):
        return self.post('wing', '/deliver-report', expect, session='S', id=original)

    def archive(self, expect=200, **overrides):
        body = sample()['archive']
        body.update(overrides)
        return self.post('desk', '/archives', expect, **body)

    def history(self, original='K', expect=200):
        return self.get('desk', '/archives', expect, session='S', id=original)

    def displays(self, **filters):
        return self.get('wing', '/displays', session='S', **filters)['actions']

    def acknowledgments(self, **filters):
        return self.get('desk', '/acknowledgments', session='S', **filters)['actions']


def ids(actions):
    return [action['id'] for action in actions]


def mixed_case(theater):
    theater.open()
    theater.cue('M0')
    theater.fault('/accept', 'lose')
    theater.deliver_cue('M0', 202)
    theater.fault('/accept')
    theater.report('R')
    theater.cue('M1')
    theater.fault('/handoff', 'block')
    pending = theater.archive(202)
    theater.fault('/handoff')
    theater.cue('M2', 'B')
    theater.deliver_cue('M2')
    theater.deliver_report('R')
    official = theater.archive()
    return pending, official
