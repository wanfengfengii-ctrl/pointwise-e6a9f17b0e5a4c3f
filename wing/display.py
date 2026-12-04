from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DisplayRecord:
    session: str
    id: str
    seq: int
    cue: str
    text: str

    @classmethod
    def from_action(cls, action):
        return cls(action.session, action.id, action.seq, action.data['cue'], action.data['text'])

    def wire(self):
        return asdict(self)


class DisplayBoard:
    def __init__(self, catalog, journal):
        self.catalog = catalog
        self.journal = journal

    def light(self, conn, session, original, data, source_seq, params):
        action = self.journal.append(conn, session, 'display', original, data, source_seq)
        return self.journal.record_receipt(conn, action, params)

    def read(self, session, original=None, seq=None):
        with self.journal.database.read() as conn:
            self.catalog.require_open(conn, session)
            actions = self.journal.read_actions(conn, session, kind='display', original=original, seq=seq)
            return [DisplayRecord.from_action(action).wire() for action in actions]
