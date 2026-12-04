from protocol import encode
from tests.support import Theater, ids, mixed_case


def main():
    with Theater() as theater:
        pending, original = mixed_case(theater)
        archive = original['archive']
        actual = {'status': original['status'], 'desk_cut': archive['desk_cut'],
                  'wing_cut': archive['wing_cut'], 'displayed': ids(archive['displayed']),
                  'acknowledged': ids(archive['acknowledged']),
                  'desk_to_wing_inflight': archive['desk_to_wing_inflight'],
                  'wing_to_desk_inflight': archive['wing_to_desk_inflight']}
        expected = {'status': 'official', 'desk_cut': 2, 'wing_cut': 2, 'displayed': ['M0'],
                    'acknowledged': [], 'desk_to_wing_inflight': ['M1'], 'wing_to_desk_inflight': ['R']}
        live_at_issue = ids(theater.displays())
        theater.deliver_cue('M1')
        theater.restart()
        downstream = {'live_at_issue': live_at_issue, 'live_now': ids(theater.displays()),
                      'original_retained': theater.history() == original,
                      'initially_pending': pending['status'] == 'pending' and 'receipt' not in pending}
        expected_downstream = {'live_at_issue': ['M0', 'M2'], 'live_now': ['M0', 'M2', 'M1'],
                               'original_retained': True, 'initially_pending': True}
        if actual != expected or downstream != expected_downstream:
            raise AssertionError({'archive': actual, 'downstream': downstream})
        print('POINTWISE_SCENARIO ' + encode({
            'case_id': 'V6',
            'input': ['发送并亮牌 M0，失答', '发送 R', '发送 M1，暂不投递', '受理 K，暂停交接',
                      '发送并亮牌 M2', '核认 R', '办妥 K', '投递 M1，重开后复领 K'],
            'expected': expected, 'actual': actual, 'downstream_expected': expected_downstream,
            'downstream_actual': downstream,
            'code_paths': ['desk/send.py', 'wing/accept.py', 'wing/handoff.py', 'review/request.py',
                           'review/reconcile.py', 'review/history.py'],
            'oracle': '手列舞监前缀为 M0、M1，侧台在 M2 实显前的前缀为亮 M0、发 R。用原号差集和原件全量比较核对。',
        }))


if __name__ == '__main__':
    main()
