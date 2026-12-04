from protocol import Problem, decode, encode


class ReviewStore:
    def __init__(self, database):
        self.database = database
        database.install('''CREATE TABLE IF NOT EXISTS reviews (
            id TEXT PRIMARY KEY, session TEXT NOT NULL, label TEXT NOT NULL,
            desk_cut INTEGER NOT NULL CHECK(desk_cut >= 0), official TEXT)''')

    def get(self, conn, original):
        row = conn.execute('SELECT * FROM reviews WHERE id=?', (original,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        if result['official'] is not None:
            result['official'] = decode(result['official'])
        return result

    def insert_pending(self, conn, session, original, label, desk_cut):
        conn.execute('INSERT INTO reviews (id, session, label, desk_cut) VALUES (?, ?, ?, ?)',
                     (original, session, label, desk_cut))
        return self.get(conn, original)

    def commit_issue(self, conn, original, result):
        conn.execute('UPDATE reviews SET official=? WHERE id=? AND official IS NULL',
                     (encode(result), original))
        return self.get(conn, original)['official']

    def require(self, conn, session, original):
        record = self.get(conn, original)
        if record is None or record['session'] != session:
            raise Problem(404, 'unknown_archive', 'no archive with that session and ID')
        return record
