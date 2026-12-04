from dataclasses import asdict, dataclass

from protocol import Problem, decode, encode, peer_request


@dataclass(frozen=True)
class WingHandoff:
    session: str
    id: str
    desk_cut: int
    wing_cut: int
    observed_head: int
    next_display: dict | None
    actions: list[dict]

    def wire(self):
        return asdict(self)


def install_handoffs(database):
    database.install('''CREATE TABLE IF NOT EXISTS wing_handoffs (
        session TEXT NOT NULL, id TEXT NOT NULL, evidence TEXT NOT NULL,
        PRIMARY KEY(session, id))''')


def collect_handoff(catalog, journal, peer, session, original):
    with journal.database.read() as conn:
        catalog.require_open(conn, session)
        prior = read_handoff(conn, session, original)
    if prior is not None:
        return prior

    stamp = peer_request(peer, 'GET', '/archive-request', query={'session': session, 'id': original})
    desk_cut = stamp.get('desk_cut')
    if (stamp.get('session') != session or stamp.get('id') != original
            or type(desk_cut) is not int or desk_cut < 0):
        raise Problem(422, 'invalid_cut', 'the desk has not supplied a usable archive boundary')

    with journal.transaction() as conn:
        prior = read_handoff(conn, session, original)
        if prior is not None:
            return prior
        observed_head = journal.high_watermark(conn, session)
        actions = journal.read_actions(conn, session, cut=observed_head)
        # A display sourced from a post-request send proves its immediately preceding
        # wing prefix existed after the request. Otherwise the current prefix works.
        outside = next((action for action in actions
                        if action.kind == 'display' and action.source_seq > desk_cut), None)
        cut = outside.seq - 1 if outside else observed_head
        evidence = WingHandoff(session, original, desk_cut, cut, observed_head,
                               outside.wire() if outside else None,
                               [action.wire() for action in actions if action.seq <= cut]).wire()
        conn.execute('INSERT INTO wing_handoffs VALUES (?, ?, ?)', (session, original, encode(evidence)))
        return evidence


def read_handoff(conn, session, original):
    row = conn.execute('SELECT evidence FROM wing_handoffs WHERE session=? AND id=?',
                       (session, original)).fetchone()
    return decode(row['evidence']) if row else None
