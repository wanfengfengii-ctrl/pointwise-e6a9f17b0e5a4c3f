from actions import DeliveryReplies
from protocol import Database, JsonHandler, Problem, fields, peer_request, selection, server_for, strings
from session.catalog import SessionCatalog
from session.opening import confirm_opening, open_from_peer, read_issued_status
from wing.accept import accept_cue
from wing.display import DisplayBoard
from wing.handoff import collect_handoff, install_handoffs
from wing.journal import WingJournal
from wing.report import get_sent_report, send_report


class WingApplication:
    def __init__(self, database_path, desk_url):
        self.peer = desk_url
        self.database = Database(database_path, 'wing')
        self.catalog = SessionCatalog(self.database)
        self.journal = WingJournal(self.database)
        self.board = DisplayBoard(self.catalog, self.journal)
        self.replies = DeliveryReplies(self.database)
        install_handoffs(self.database)

    def load(self, session, endpoint, revision):
        remote = peer_request(self.peer, 'GET', '/sessions', query={'session': session})
        card = read_issued_status(remote, session)
        with self.database.write() as conn:
            self.catalog.save_issued(conn, card)
            return confirm_opening(self.catalog, conn, session, 'wing', endpoint, revision)

    def open(self, session):
        with self.database.read() as conn:
            current = self.catalog.status(conn, session)
        if current['open']:
            return current
        remote = peer_request(self.peer, 'GET', '/sessions', query={'session': session})
        return open_from_peer(self.catalog, session, 'wing', remote)

    def deliver(self, session, original):
        report = get_sent_report(self.catalog, self.journal, session, original)
        with self.database.read() as conn:
            source = self.catalog.require_open(conn, session).bindings.wing
        return self.replies.deliver(self.peer, '/acknowledge', source, report, 'ack')


class WingRequestHandler(JsonHandler):
    def route(self, method, path, query, body):
        app = self.server.app
        if method == 'GET':
            return 200, self.read(app, path, query)
        fields(query, ())
        return self.write(app, path, body)

    def read(self, app, path, query):
        if path == '/sessions':
            fields(query, ('session',))
            with app.database.read() as conn:
                return app.catalog.status(conn, *strings(query, 'session'))
        if path == '/displays':
            return {'actions': app.board.read(*selection(query))}
        if path == '/sent-report':
            fields(query, ('session', 'id'))
            return get_sent_report(app.catalog, app.journal, *strings(query, 'session', 'id')).wire()
        if path == '/report-reply':
            fields(query, ('session', 'id'))
            session, original = strings(query, 'session', 'id')
            with app.database.read() as conn:
                app.catalog.require_open(conn, session)
                reply = app.replies.get(conn, session, original)
            if reply is None:
                raise Problem(404, 'unknown_reply', 'no confirmed reply for this report')
            return reply
        raise Problem(404, 'unknown_route', 'unknown wing read endpoint')

    def write(self, app, path, body):
        if path == '/load':
            fields(body, ('session', 'endpoint', 'revision'))
            return 200, app.load(*strings(body, 'session', 'endpoint', 'revision'))
        if path == '/open':
            fields(body, ('session',))
            return 200, app.open(*strings(body, 'session'))
        if path == '/accept':
            fields(body, ('session', 'id', 'cue', 'source'))
            values = strings(body, 'session', 'id', 'cue', 'source')
            return 200, accept_cue(app.catalog, app.journal, app.board, app.peer, *values)
        if path == '/reports':
            fields(body, ('session', 'id', 'report', 'cue'))
            values = strings(body, 'session', 'id', 'report', 'cue')
            return 200, send_report(app.catalog, app.journal, *values)
        if path == '/deliver-report':
            fields(body, ('session', 'id'))
            return app.deliver(*strings(body, 'session', 'id'))
        if path == '/handoff':
            fields(body, ('session', 'id'))
            return 200, collect_handoff(app.catalog, app.journal, app.peer, *strings(body, 'session', 'id'))
        raise Problem(404, 'unknown_route', 'unknown wing write endpoint')


def serve_wing(database_path, address, desk_url):
    return server_for(WingRequestHandler, WingApplication(database_path, desk_url), address)
