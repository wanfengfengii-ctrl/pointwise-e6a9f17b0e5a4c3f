from actions import verify_origin
from protocol import Problem
from script.references import allows_report


def acknowledge_report(catalog, journal, receipts, peer, session, original, report, cue, source):
    params = {'report': report, 'cue': cue, 'source': source}
    with journal.database.read() as conn:
        card = catalog.require_open(conn, session)
        prior = receipts.lookup(conn, session, 'ack', original, params)
    if prior is not None:
        return prior
    if source != card.bindings.wing:
        raise Problem(422, 'invalid_origin', 'report source is not the bound wing')
    definition = card.definition(report, 'report')
    if not allows_report(card.references, report, cue):
        raise Problem(422, 'report_not_allowed', 'the frozen card disallows this report reference')
    data = {'report': report, 'cue': cue, 'text': definition.text}
    source_seq = verify_origin(peer, '/sent-report', session, original, 'report', data)
    with journal.transaction() as conn:
        prior = receipts.lookup(conn, session, 'ack', original, params)
        if prior is not None:
            return prior
        action = journal.append(conn, session, 'ack', original, data, source_seq)
        return receipts.record(conn, action, params)


def read_acknowledgments(catalog, journal, session, original=None, seq=None):
    with journal.database.read() as conn:
        catalog.require_open(conn, session)
        return [action.wire() for action in journal.acknowledgments(conn, session, original, seq)]
