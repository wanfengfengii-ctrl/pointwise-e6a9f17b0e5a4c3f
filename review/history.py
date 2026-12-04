def archive_view(record):
    if record['official'] is not None:
        return record['official']
    return {'status': 'pending', 'session': record['session'], 'id': record['id'], 'label': record['label']}


def read_archive(store, session, original):
    with store.database.read() as conn:
        return archive_view(store.require(conn, session, original))
