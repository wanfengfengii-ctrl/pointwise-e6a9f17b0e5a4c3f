from session.catalog import IssuedSession


def issue_session(drafts, catalog, session, draft, bindings):
    checked = drafts.get_checked(draft)
    issued = IssuedSession(session, checked.id, bindings, checked.cues, checked.references)
    with catalog.database.write() as conn:
        catalog.save_issued(conn, issued)
        return catalog.status(conn, session)
