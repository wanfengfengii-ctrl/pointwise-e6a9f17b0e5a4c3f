from actions import Action, ActionLog

DeskAction = Action


class DeskJournal:
    def __init__(self, database):
        self.database = database
        self.log = ActionLog(database)

    def transaction(self):
        return self.database.write()

    def append(self, conn, session, kind, original, data, source_seq=None):
        if (kind, source_seq is None) not in (('send', True), ('ack', False)):
            raise ValueError('invalid desk action or missing report source sequence')
        return self.log.append(conn, session, kind, original, data, source_seq)

    def high_watermark(self, conn, session):
        return self.log.high_watermark(conn, session)

    def read_prefix(self, conn, session, cut):
        return self.log.read(conn, session, cut=cut)

    def get_send(self, conn, session, original):
        return self.log.find(conn, session, 'send', original)

    def acknowledgments(self, conn, session, original, seq):
        return self.log.read(conn, session, kind='ack', original=original, seq=seq)
