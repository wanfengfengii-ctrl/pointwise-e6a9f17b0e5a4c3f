from protocol import Problem


def send_cue(catalog, journal, receipts, session, original, cue):
    params = {'cue': cue}
    with journal.transaction() as conn:
        card = catalog.require_open(conn, session)
        prior = receipts.lookup(conn, session, 'send', original, params)
        if prior is not None:
            return prior
        definition = card.definition(cue, 'cue')
        action = journal.append(conn, session, 'send', original, {'cue': cue, 'text': definition.text})
        return receipts.record(conn, action, params)


def get_sent_cue(catalog, journal, session, original):
    with journal.database.read() as conn:
        catalog.require_open(conn, session)
        sent = journal.get_send(conn, session, original)
    if sent is None:
        raise Problem(404, 'unknown_send', 'no original cue send with that ID')
    return sent
