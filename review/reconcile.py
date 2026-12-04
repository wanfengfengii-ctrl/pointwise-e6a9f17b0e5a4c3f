from dataclasses import dataclass


class ArchiveEvidenceError(ValueError):
    pass


@dataclass(frozen=True)
class ArchiveFacts:
    session: str
    desk_cut: int
    wing_cut: int
    desk_actions: list[dict]
    wing_actions: list[dict]


def split_prefix(session, cut, actions, send_kind, acceptance_kind):
    if type(cut) is not int or cut < 0 or not isinstance(actions, list) or len(actions) != cut:
        raise ArchiveEvidenceError('incomplete local prefix')
    sends, acceptances = {}, {}
    for seq, record in enumerate(actions, start=1):
        if not isinstance(record, dict):
            raise ArchiveEvidenceError('invalid action record')
        original = record.get('id')
        kind = record.get('kind')
        source_seq = record.get('source_seq')
        if (type(record.get('seq')) is not int or record['seq'] != seq or record.get('session') != session
                or not isinstance(original, str) or not original or not isinstance(record.get('data'), dict)):
            raise ArchiveEvidenceError('invalid action identity, content or local sequence')
        if kind == send_kind and source_seq is None:
            collection = sends
        elif kind == acceptance_kind and type(source_seq) is int and source_seq > 0:
            collection = acceptances
        else:
            raise ArchiveEvidenceError('invalid action kind or original source sequence')
        if original in collection:
            raise ArchiveEvidenceError('duplicate original ID within an action kind')
        collection[original] = record
    return sends, acceptances


def inflight(sends, acceptances):
    for original, accepted in acceptances.items():
        sent = sends.get(original)
        if (sent is None or sent['seq'] != accepted['source_seq']
                or sent['data'] != accepted['data']):
            raise ArchiveEvidenceError('acceptance is missing its matching original send in the peer prefix')
    return [original for original in sends if original not in acceptances]


def reconcile_archive(facts):
    sent_cues, acknowledged = split_prefix(facts.session, facts.desk_cut, facts.desk_actions, 'send', 'ack')
    sent_reports, displayed = split_prefix(facts.session, facts.wing_cut, facts.wing_actions, 'report', 'display')
    return {'desk_cut': facts.desk_cut, 'wing_cut': facts.wing_cut,
            'displayed': list(displayed.values()), 'acknowledged': list(acknowledged.values()),
            'desk_to_wing_inflight': inflight(sent_cues, displayed),
            'wing_to_desk_inflight': inflight(sent_reports, acknowledged)}
