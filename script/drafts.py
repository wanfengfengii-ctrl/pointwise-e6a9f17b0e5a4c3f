from dataclasses import dataclass

from protocol import Problem, decode, encode
from script.check import check_draft
from script.cues import CueDefinition
from script.references import ReportReference


@dataclass(frozen=True)
class CheckedDraft:
    id: str
    cues: tuple[CueDefinition, ...]
    references: tuple[ReportReference, ...]

    def wire(self):
        return {'draft': self.id, 'cues': [cue.wire() for cue in self.cues],
                'references': [reference.wire() for reference in self.references]}


class DraftCatalog:
    def __init__(self, database):
        self.database = database
        database.install('CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, checked TEXT NOT NULL)')

    def submit(self, draft, cues, references):
        checked = CheckedDraft(draft, *check_draft(cues, references))
        canonical = encode(checked.wire())
        with self.database.write() as conn:
            row = conn.execute('SELECT checked FROM drafts WHERE id=?', (draft,)).fetchone()
            if row is not None and row['checked'] != canonical:
                raise Problem(409, 'draft_conflict', 'use a new draft ID for changed content')
            if row is None:
                conn.execute('INSERT INTO drafts VALUES (?, ?)', (draft, canonical))
        return checked

    def get_checked(self, draft):
        with self.database.read() as conn:
            row = conn.execute('SELECT checked FROM drafts WHERE id=?', (draft,)).fetchone()
        if row is None:
            raise Problem(404, 'unknown_draft', 'no checked draft with that ID')
        payload = decode(row['checked'])
        return CheckedDraft(draft, tuple(CueDefinition.parse(cue) for cue in payload['cues']),
                            tuple(ReportReference.parse(ref) for ref in payload['references']))
