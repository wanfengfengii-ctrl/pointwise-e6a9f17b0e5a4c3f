from actions import Action, ActionLog, ReceiptBook
from protocol import Problem

WingAction = Action


class WingJournal:
    def __init__(self, database):
        self.database = database
        self.log = ActionLog(database)
        self.receipts = ReceiptBook(database, Problem)

    def transaction(self):
        return self.database.write()

    def append(self, conn, session, kind, original, data, source_seq=None):
        if (kind, source_seq is None) not in (('report', True), ('display', False)):
            raise ValueError('invalid wing action or missing cue source sequence')
        return self.log.append(conn, session, kind, original, data, source_seq)

    def high_watermark(self, conn, session):
        return self.log.high_watermark(conn, session)

    def read_actions(self, conn, session, *, cut=None, kind=None, original=None, seq=None):
        return self.log.read(conn, session, cut=cut, kind=kind, original=original, seq=seq)

    def lookup_receipt(self, conn, session, kind, original, params):
        return self.receipts.lookup(conn, session, kind, original, params)

    def record_receipt(self, conn, action, params):
        return self.receipts.record(conn, action, params)

    def get_report(self, conn, session, original):
        return self.log.find(conn, session, 'report', original)
