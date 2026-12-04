from actions import ReceiptBook
from protocol import Problem


class DeskReceiptConflict(Problem):
    pass


class DeskReceipts:
    def __init__(self, database):
        self.book = ReceiptBook(database, DeskReceiptConflict)

    def lookup(self, conn, session, kind, original, params):
        return self.book.lookup(conn, session, kind, original, params)

    def record(self, conn, action, params):
        return self.book.record(conn, action, params)
