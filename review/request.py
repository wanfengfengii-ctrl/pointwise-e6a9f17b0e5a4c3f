from dataclasses import dataclass

from protocol import Offline, Problem, peer_request
from review.history import archive_view, read_archive
from review.issue import issue_archive
from review.reconcile import ArchiveEvidenceError, ArchiveFacts


@dataclass(frozen=True)
class ReviewRequest:
    session: str
    id: str
    label: str


def request_archive(catalog, journal, store, peer, request):
    with journal.transaction() as conn:
        record = store.get(conn, request.id)
        if record is None:
            catalog.require_open(conn, request.session)
            cut = journal.high_watermark(conn, request.session)
            store.insert_pending(conn, request.session, request.id, request.label, cut)
        elif (record['session'], record['label']) != (request.session, request.label):
            raise Problem(409, 'archive_conflict', 'archive ID is already bound to different parameters')
    return resume_archive(journal, store, peer, request)


def resume_archive(journal, store, peer, request):
    current = read_archive(store, request.session, request.id)
    if current['status'] == 'official':
        return current
    try:
        evidence = peer_request(peer, 'POST', '/handoff', body={'session': request.session, 'id': request.id})
    except (Offline, Problem):
        return read_archive(store, request.session, request.id)
    with journal.transaction() as conn:
        record = store.require(conn, request.session, request.id)
        if record['official'] is not None:
            return record['official']
        try:
            facts = archive_facts(conn, journal, record, evidence)
            return issue_archive(store, conn, record, facts)
        except ArchiveEvidenceError:
            return archive_view(record)


def archive_facts(conn, journal, record, evidence):
    session = record['session']
    desk_cut = record['desk_cut']
    wing_cut = evidence.get('wing_cut')
    head = evidence.get('observed_head')
    if (evidence.get('session') != session or evidence.get('id') != record['id']
            or type(evidence.get('desk_cut')) is not int or evidence['desk_cut'] != desk_cut
            or type(wing_cut) is not int or type(head) is not int or not 0 <= wing_cut <= head
            or 'next_display' not in evidence):
        raise ArchiveEvidenceError('handoff does not match the fixed request boundary')
    boundary = evidence['next_display']
    if boundary is None:
        if wing_cut != head:
            raise ArchiveEvidenceError('a historical boundary needs an excluded display')
    else:
        check_excluded_display(conn, journal, session, desk_cut, wing_cut, head, boundary)
    desk_actions = [action.wire() for action in journal.read_prefix(conn, session, desk_cut)]
    return ArchiveFacts(session, desk_cut, wing_cut, desk_actions, evidence.get('actions'))


def check_excluded_display(conn, journal, session, desk_cut, wing_cut, head, boundary):
    if (not isinstance(boundary, dict) or boundary.get('session') != session
            or boundary.get('kind') != 'display' or not isinstance(boundary.get('id'), str)
            or type(boundary.get('seq')) is not int or boundary['seq'] != wing_cut + 1
            or boundary['seq'] > head or type(boundary.get('source_seq')) is not int
            or boundary['source_seq'] <= desk_cut):
        raise ArchiveEvidenceError('invalid first excluded display')
    sent = journal.get_send(conn, session, boundary['id'])
    if sent is None or sent.seq != boundary['source_seq'] or sent.data != boundary.get('data'):
        raise ArchiveEvidenceError('the excluded display is missing its post-request send')
