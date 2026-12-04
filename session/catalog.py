from dataclasses import dataclass
from hashlib import sha256

from protocol import Problem, decode, encode, fields, strings
from script.cues import CueDefinition
from script.references import ReportReference
from session.endpoints import EndpointBinding, check_endpoint_binding


@dataclass(frozen=True)
class IssuedSession:
    session: str
    draft: str
    bindings: EndpointBinding
    cues: tuple[CueDefinition, ...]
    references: tuple[ReportReference, ...]

    def wire(self):
        return {'session': self.session, 'draft': self.draft, 'bindings': self.bindings.wire(),
                'cues': [cue.wire() for cue in self.cues],
                'references': [ref.wire() for ref in self.references]}

    @classmethod
    def parse(cls, card):
        fields(card, ('session', 'draft', 'bindings', 'cues', 'references'))
        session, draft = strings(card, 'session', 'draft')
        return cls(session, draft, EndpointBinding.parse(card['bindings']),
                   tuple(CueDefinition.parse(cue) for cue in card['cues']),
                   tuple(ReportReference.parse(ref) for ref in card['references']))

    @property
    def revision(self):
        return sha256(encode(self.wire()).encode('utf-8')).hexdigest()

    def definition(self, original, kind):
        for cue in self.cues:
            if cue.id == original and cue.kind == kind:
                return cue
        raise Problem(422, 'unknown_definition', f'no issued {kind} with that ID')


class SessionCatalog:
    def __init__(self, database):
        self.database = database
        database.install(
            '''CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY, card TEXT NOT NULL, opened INTEGER NOT NULL DEFAULT 0)''',
            '''CREATE TABLE IF NOT EXISTS loaded_endpoints (
                session TEXT NOT NULL REFERENCES sessions(id), role TEXT NOT NULL,
                endpoint TEXT NOT NULL, revision TEXT NOT NULL, PRIMARY KEY(session, role))''',
        )

    def save_issued(self, conn, card):
        canonical = encode(card.wire())
        row = conn.execute('SELECT card FROM sessions WHERE id=?', (card.session,)).fetchone()
        if row is None:
            conn.execute('INSERT INTO sessions (id, card) VALUES (?, ?)', (card.session, canonical))
        elif row['card'] != canonical:
            raise Problem(409, 'session_conflict', 'the session already has a different frozen card')

    def get(self, conn, session):
        row = self.row(conn, session)
        return IssuedSession.parse(decode(row['card']))

    def row(self, conn, session):
        row = conn.execute('SELECT card, opened FROM sessions WHERE id=?', (session,)).fetchone()
        if row is None:
            raise Problem(404, 'unknown_session', 'no issued session with that ID')
        return row

    def record_loading(self, conn, session, role, endpoint, revision):
        card = self.get(conn, session)
        check_endpoint_binding(card.bindings, role, endpoint, revision, card.revision)
        conn.execute('INSERT OR IGNORE INTO loaded_endpoints VALUES (?, ?, ?, ?)',
                     (session, role, endpoint, revision))

    def loading(self, conn, session):
        return {row['role']: {'endpoint': row['endpoint'], 'revision': row['revision']}
                for row in conn.execute('SELECT * FROM loaded_endpoints WHERE session=? ORDER BY role', (session,))}

    def mark_open(self, conn, session):
        card = self.get(conn, session)
        loaded = self.loading(conn, session)
        for role in ('desk', 'wing'):
            if role not in loaded:
                raise Problem(409, 'not_loaded', f'{role} has not confirmed the frozen session')
            check_endpoint_binding(card.bindings, role, loaded[role]['endpoint'], loaded[role]['revision'], card.revision)
        conn.execute('UPDATE sessions SET opened=1 WHERE id=?', (session,))

    def require_open(self, conn, session):
        row = self.row(conn, session)
        if not row['opened']:
            raise Problem(409, 'not_open', 'session is not open on this endpoint')
        return IssuedSession.parse(decode(row['card']))

    def status(self, conn, session):
        row = self.row(conn, session)
        card = IssuedSession.parse(decode(row['card']))
        return {'card': card.wire(), 'revision': card.revision,
                'loaded': self.loading(conn, session), 'open': bool(row['opened'])}
