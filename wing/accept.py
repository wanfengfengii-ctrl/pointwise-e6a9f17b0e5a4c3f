from actions import verify_origin
from protocol import Problem


def accept_cue(catalog, journal, board, peer, session, original, cue, source):
    params = {'cue': cue, 'source': source}
    with journal.database.read() as conn:
        card = catalog.require_open(conn, session)
        prior = journal.lookup_receipt(conn, session, 'display', original, params)
    if prior is not None:
        return prior
    if source != card.bindings.desk:
        raise Problem(422, 'invalid_origin', 'cue source is not the bound desk')
    definition = card.definition(cue, 'cue')
    data = {'cue': cue, 'text': definition.text}
    source_seq = verify_origin(peer, '/sent-cue', session, original, 'send', data)
    with journal.transaction() as conn:
        prior = journal.lookup_receipt(conn, session, 'display', original, params)
        if prior is not None:
            return prior
        return board.light(conn, session, original, data, source_seq, params)
