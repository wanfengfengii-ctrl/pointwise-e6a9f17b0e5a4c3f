from protocol import Problem
from script.references import allows_report


def send_report(catalog, journal, session, original, report, cue):
    params = {'report': report, 'cue': cue}
    with journal.transaction() as conn:
        card = catalog.require_open(conn, session)
        prior = journal.lookup_receipt(conn, session, 'report', original, params)
        if prior is not None:
            return prior
        definition = card.definition(report, 'report')
        if not allows_report(card.references, report, cue):
            raise Problem(422, 'report_not_allowed', 'the frozen card disallows this report reference')
        data = {'report': report, 'cue': cue, 'text': definition.text}
        action = journal.append(conn, session, 'report', original, data)
        return journal.record_receipt(conn, action, params)


def get_sent_report(catalog, journal, session, original):
    with journal.database.read() as conn:
        catalog.require_open(conn, session)
        sent = journal.get_report(conn, session, original)
    if sent is None:
        raise Problem(404, 'unknown_send', 'no original report send with that ID')
    return sent
