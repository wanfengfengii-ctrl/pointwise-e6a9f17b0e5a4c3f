from protocol import Problem
from session.catalog import IssuedSession
from session.endpoints import check_endpoint_binding


def confirm_opening(catalog, conn, session, role, endpoint, revision):
    catalog.record_loading(conn, session, role, endpoint, revision)
    return catalog.status(conn, session)


def read_issued_status(peer_status, session):
    card = IssuedSession.parse(peer_status['card'])
    if card.session != session or peer_status['revision'] != card.revision:
        raise Problem(409, 'binding_mismatch', 'peer returned a different frozen session')
    return card


def open_from_peer(catalog, session, local_role, peer_status):
    peer_card = read_issued_status(peer_status, session)
    remote_role = 'wing' if local_role == 'desk' else 'desk'
    remote = peer_status['loaded'].get(remote_role)
    if remote is None or (local_role == 'wing' and not peer_status['open']):
        raise Problem(409, 'not_loaded', 'required peer confirmation is missing')
    with catalog.database.write() as conn:
        local_card = catalog.get(conn, session)
        if peer_card != local_card:
            raise Problem(409, 'binding_mismatch', 'the two endpoints hold different frozen cards')
        check_endpoint_binding(local_card.bindings, remote_role, remote['endpoint'], remote['revision'], local_card.revision)
        catalog.record_loading(conn, session, remote_role, remote['endpoint'], remote['revision'])
        catalog.mark_open(conn, session)
        return catalog.status(conn, session)
