from dataclasses import asdict, dataclass
from http.client import HTTPException

from protocol import Offline, Problem, decode, encode, http_request


@dataclass(frozen=True)
class Action:
    session: str
    kind: str
    id: str
    seq: int
    data: dict
    source_seq: int | None = None

    def wire(self):
        return asdict(self)


class ActionLog:
    def __init__(self, database):
        database.install('''CREATE TABLE IF NOT EXISTS actions (
            session TEXT NOT NULL, seq INTEGER NOT NULL CHECK(seq > 0),
            kind TEXT NOT NULL, original TEXT NOT NULL, data TEXT NOT NULL,
            source_seq INTEGER CHECK(source_seq > 0), PRIMARY KEY(session, seq),
            UNIQUE(session, kind, original))''')

    def high_watermark(self, conn, session):
        return conn.execute('SELECT COALESCE(MAX(seq), 0) FROM actions WHERE session=?', (session,)).fetchone()[0]

    def append(self, conn, session, kind, original, data, source_seq):
        seq = self.high_watermark(conn, session) + 1
        conn.execute('INSERT INTO actions VALUES (?, ?, ?, ?, ?, ?)',
                     (session, seq, kind, original, encode(data), source_seq))
        return Action(session, kind, original, seq, data, source_seq)

    @staticmethod
    def action(row):
        return Action(row['session'], row['kind'], row['original'], row['seq'],
                      decode(row['data']), row['source_seq'])

    def find(self, conn, session, kind, original):
        row = conn.execute('SELECT * FROM actions WHERE session=? AND kind=? AND original=?',
                           (session, kind, original)).fetchone()
        return self.action(row) if row else None

    def read(self, conn, session, *, cut=None, kind=None, original=None, seq=None):
        conditions = ['session=?']
        values = [session]
        for condition, value in (('seq<=?', cut), ('kind=?', kind), ('original=?', original), ('seq=?', seq)):
            if value is not None:
                conditions.append(condition)
                values.append(value)
        sql = 'SELECT * FROM actions WHERE ' + ' AND '.join(conditions) + ' ORDER BY seq'
        return [self.action(row) for row in conn.execute(sql, values)]


class ReceiptBook:
    def __init__(self, database, conflict):
        database.install('''CREATE TABLE IF NOT EXISTS receipts (
            session TEXT NOT NULL, kind TEXT NOT NULL, original TEXT NOT NULL,
            params TEXT NOT NULL, receipt TEXT NOT NULL,
            PRIMARY KEY(session, kind, original))''')
        self.conflict = conflict

    def lookup(self, conn, session, kind, original, params):
        row = conn.execute('SELECT params, receipt FROM receipts WHERE session=? AND kind=? AND original=?',
                           (session, kind, original)).fetchone()
        if row is None:
            return None
        if row['params'] != encode(params):
            raise self.conflict(409, 'original_conflict', 'original ID is already bound to different parameters')
        return decode(row['receipt'])

    def record(self, conn, action, params):
        receipt = action.wire()
        conn.execute('INSERT INTO receipts VALUES (?, ?, ?, ?, ?)',
                     (action.session, action.kind, action.id, encode(params), encode(receipt)))
        return receipt


def verify_origin(peer, path, session, original, kind, data):
    try:
        status, origin = http_request(peer, 'GET', path, query={'session': session, 'id': original})
    except HTTPException as error:
        raise Offline('origin endpoint lost its reply') from error
    if status >= 500:
        raise Offline('origin endpoint could not verify the send')
    if (status != 200 or origin.get('session') != session or origin.get('id') != original
            or origin.get('kind') != kind or origin.get('data') != data
            or type(origin.get('seq')) is not int or origin['seq'] < 1):
        raise Problem(422, 'invalid_origin', 'no matching committed original send')
    return origin['seq']


class DeliveryReplies:
    def __init__(self, database):
        self.database = database
        database.install('''CREATE TABLE IF NOT EXISTS delivery_replies (
            session TEXT NOT NULL, original TEXT NOT NULL, reply TEXT NOT NULL,
            PRIMARY KEY(session, original))''')

    def get(self, conn, session, original):
        row = conn.execute('SELECT reply FROM delivery_replies WHERE session=? AND original=?',
                           (session, original)).fetchone()
        return decode(row['reply']) if row else None

    def deliver(self, peer, path, source, send, accepted_kind):
        body = {'session': send.session, 'id': send.id, 'source': source, 'cue': send.data['cue']}
        if 'report' in send.data:
            body['report'] = send.data['report']
        try:
            status, reply = http_request(peer, 'POST', path, body=body)
        except (Offline, HTTPException):
            return self.unconfirmed(send)
        if status >= 500:
            return self.unconfirmed(send)
        if status != 200:
            return status, reply
        if (reply.get('session') != send.session or reply.get('id') != send.id
                or reply.get('kind') != accepted_kind or reply.get('data') != send.data
                or reply.get('source_seq') != send.seq
                or type(reply.get('seq')) is not int or reply['seq'] < 1):
            return self.unconfirmed(send)
        with self.database.write() as conn:
            conn.execute('INSERT OR IGNORE INTO delivery_replies VALUES (?, ?, ?)',
                         (send.session, send.id, encode(reply)))
            return 200, self.get(conn, send.session, send.id)

    @staticmethod
    def unconfirmed(send):
        return 202, {'status': 'unconfirmed', 'session': send.session, 'id': send.id}
