from actions import DeliveryReplies
from desk.acknowledge import acknowledge_report, read_acknowledgments
from desk.journal import DeskJournal
from desk.receipts import DeskReceipts
from desk.send import get_sent_cue, send_cue
from protocol import Database, JsonHandler, Problem, fields, peer_request, selection, server_for, strings, text
from review.history import read_archive
from review.request import ReviewRequest, request_archive
from review.storage import ReviewStore
from script.drafts import DraftCatalog
from session.catalog import SessionCatalog
from session.endpoints import EndpointBinding
from session.issue import issue_session
from session.opening import confirm_opening, open_from_peer


class DeskApplication:
    def __init__(self, database_path, wing_url):
        self.peer = wing_url
        self.database = Database(database_path, 'desk')
        self.drafts = DraftCatalog(self.database)
        self.catalog = SessionCatalog(self.database)
        self.journal = DeskJournal(self.database)
        self.receipts = DeskReceipts(self.database)
        self.replies = DeliveryReplies(self.database)
        self.reviews = ReviewStore(self.database)

    def open(self, session):
        with self.database.read() as conn:
            current = self.catalog.status(conn, session)
        if current['open']:
            return current
        try:
            remote = peer_request(self.peer, 'GET', '/sessions', query={'session': session})
        except Problem as error:
            if error.status != 404:
                raise
            raise Problem(409, 'not_loaded', 'wing has not loaded the session') from error
        return open_from_peer(self.catalog, session, 'desk', remote)

    def deliver(self, session, original):
        sent = get_sent_cue(self.catalog, self.journal, session, original)
        with self.database.read() as conn:
            source = self.catalog.require_open(conn, session).bindings.desk
        return self.replies.deliver(self.peer, '/accept', source, sent, 'display')


class DeskRequestHandler(JsonHandler):
    def route(self, method, path, query, body):
        app = self.server.app
        if method == 'GET':
            return 200, self.read(app, path, query)
        fields(query, ())
        return self.write(app, path, body)

    def read(self, app, path, query):
        if path == '/drafts':
            fields(query, ('draft',))
            return app.drafts.get_checked(*strings(query, 'draft')).wire()
        if path == '/sessions':
            fields(query, ('session',))
            with app.database.read() as conn:
                return app.catalog.status(conn, *strings(query, 'session'))
        if path == '/acknowledgments':
            return {'actions': read_acknowledgments(app.catalog, app.journal, *selection(query))}
        if path in ('/sent-cue', '/cue-reply', '/archives', '/archive-request'):
            fields(query, ('session', 'id'))
            session, original = strings(query, 'session', 'id')
            if path == '/sent-cue':
                return get_sent_cue(app.catalog, app.journal, session, original).wire()
            if path == '/archives':
                return read_archive(app.reviews, session, original)
            with app.database.read() as conn:
                if path == '/archive-request':
                    record = app.reviews.require(conn, session, original)
                    return {'session': session, 'id': original, 'desk_cut': record['desk_cut']}
                app.catalog.require_open(conn, session)
                reply = app.replies.get(conn, session, original)
            if reply is None:
                raise Problem(404, 'unknown_reply', 'no confirmed reply for this cue')
            return reply
        raise Problem(404, 'unknown_route', 'unknown desk read endpoint')

    def write(self, app, path, body):
        if path == '/drafts':
            fields(body, ('draft', 'cues', 'references'))
            draft = text(body['draft'], 'draft')
            return 200, app.drafts.submit(draft, body['cues'], body['references']).wire()
        if path == '/sessions':
            fields(body, ('session', 'draft', 'bindings'))
            session, draft = strings(body, 'session', 'draft')
            return 200, issue_session(app.drafts, app.catalog, session, draft, EndpointBinding.parse(body['bindings']))
        if path == '/load':
            fields(body, ('session', 'endpoint', 'revision'))
            session, endpoint, revision = strings(body, 'session', 'endpoint', 'revision')
            with app.database.write() as conn:
                return 200, confirm_opening(app.catalog, conn, session, 'desk', endpoint, revision)
        if path == '/open':
            fields(body, ('session',))
            return 200, app.open(*strings(body, 'session'))
        if path == '/cues':
            fields(body, ('session', 'id', 'cue'))
            return 200, send_cue(app.catalog, app.journal, app.receipts, *strings(body, 'session', 'id', 'cue'))
        if path == '/deliver-cue':
            fields(body, ('session', 'id'))
            return app.deliver(*strings(body, 'session', 'id'))
        if path == '/acknowledge':
            fields(body, ('session', 'id', 'report', 'cue', 'source'))
            values = strings(body, 'session', 'id', 'report', 'cue', 'source')
            return 200, acknowledge_report(app.catalog, app.journal, app.receipts, app.peer, *values)
        if path == '/archives':
            fields(body, ('session', 'id'), ('label',))
            request = ReviewRequest(*strings(body, 'session', 'id'), text(body.get('label', '中场'), 'label'))
            result = request_archive(app.catalog, app.journal, app.reviews, app.peer, request)
            return (200 if result['status'] == 'official' else 202), result
        raise Problem(404, 'unknown_route', 'unknown desk write endpoint')


def serve_desk(database_path, address, wing_url):
    return server_for(DeskRequestHandler, DeskApplication(database_path, wing_url), address)
