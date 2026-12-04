from review.reconcile import reconcile_archive


def issue_archive(store, conn, request, facts):
    archive = reconcile_archive(facts)
    identity = {'session': request['session'], 'id': request['id']}
    receipt = {**identity, 'desk_cut': archive['desk_cut'], 'wing_cut': archive['wing_cut']}
    result = {'status': 'official', **identity, 'label': request['label'],
              'archive': archive, 'receipt': receipt}
    return store.commit_issue(conn, request['id'], result)
