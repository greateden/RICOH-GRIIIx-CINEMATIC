"""IIIx mode progression, finish service and false-positive stop controls."""
import unittest

from grlab.contents import contents
from grlab.restart import restart
from run import GR3X, GR4, III, IV, View, inspect, read_json


class RestartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_json('restart-bound.json')

    def test_both_clips_agree_with_saved_transitions(self):
        self.assertFalse(self.data['camera_tested'])
        self.assertIsNone(self.data['actual_files_closed'])
        self.assertIsNone(self.data['measured_latency_ms'])
        self.assertTrue(self.data['log_v2_clips_match'])
        original = {tuple(r['live']): r for r in read_json('recording.json')['transitions']
                    if r['override_proposal'] is None}
        runs = [self.data['ordinary'], *self.data['fixed']]
        self.assertEqual([r['view'] for r in runs], [[6, 4], [38, 4], [36, 16]])
        for run in runs:
            first, second = run['clips']
            self.assertEqual(first, second)
            for key in ('messages', 'config'):
                self.assertEqual(first[key], original[tuple(run['view'])][key])
            for key in ('mode', 'return'):
                self.assertEqual(first[key], [[1, 512], [2, 512], [0, 0]])
            self.assertEqual(first['active'], ['0x4010008', 'timing', '0x4bc41001'])
            self.assertEqual(first['stopped'], ['0x4010009'])

    def test_finish_chain(self):
        row = self.data['ordinary']['clips'][0]
        self.assertEqual((row['rate_code'], row['group'], row['stop_request']), (4, 12, '0x4b441004'))
        self.assertEqual(row['first'], ['0x30a1002', '0x2c480802', '0x4010026'])
        self.assertEqual(row['last'], ['0x30a1007', '0x2c480806', '0x4010027'])
        self.assertEqual(row['media'], dict(waits=[524288, 2, 32], resumed=True, inner_return=1,
                         requested_replies=['0x74002', '0x10002', '0x1000c'],
                         media_reply='0x80000a', service_wait=262144))

    def test_wait_alone_does_not_identify_the_service(self):
        observed = read_json('contents-bound.json')
        self.assertEqual(observed['first_signal'], {'0x72004': 524288, '0x74002': 524288})
        original = read_json('restart.json')
        def update(rows):
            if rows:
                self.assertEqual(rows[0], '0x72004')
                rows[0] = '0x74002'
        for run in [original['ordinary'], *original['fixed']]:
            for clip in run['clips']:
                update(clip['media']['requested_replies'])
        for case in original['ordinary']['delays']['cases'].values():
            update(case['requested_replies'])
        self.assertEqual(original, self.data)

    def test_finish_is_conditional(self):
        delays = self.data['ordinary']['delays']
        self.assertEqual(delays['drain_gates'], [
            dict(offset=n, ready=False, retry_argument=64) for n in (1252, 1448, 1658)])
        for i, name in enumerate(('first', 'close', 'last', 'service')):
            case = delays['cases'][name+'_missing']
            self.assertEqual(case['waits'], [524288, 2, 32][:i+1])
            self.assertFalse(case['resumed'] or case['callbacks'])
            self.assertEqual(case['active'], 1)

    def test_stop_callback_is_insufficient(self):
        cases = self.data['ordinary']['delays']['cases']
        self.assertEqual(cases['close_status_one']['inner_return'], 0)
        self.assertEqual(cases['alternate_dispatch']['waits'], [])
        for key in ('close_status_one', 'alternate_dispatch'):
            self.assertEqual(cases[key]['callbacks'], ['0x4010009'])
        controls = self.data['ordinary']['controls']
        self.assertTrue(controls['return_accepted_while_active'])
        self.assertEqual(controls['last_only_flags'], 256)
        self.assertEqual(controls['duplicate_argument_one_flags'], 384)
        self.assertNotIn('0x4010009', controls['last_only'])
        self.assertEqual(controls['reversed_pair'], ['0x4010009'])
        self.assertEqual(controls['stale_pair'], ['0x4010009'])

    def test_close_dispatch_distinguishes_failed_and_unavailable(self):
        data = read_json('contents-bound.json')
        previous = read_json('contents.json')['cases']
        self.assertFalse(data['camera_tested'])
        self.assertIsNone(data['file_durability'])
        for name, row in data['cases'].items():
            accepted = name not in ('refused', 'unavailable')
            self.assertEqual(row.pop('first_status'), int(name == 'first_refused'))
            self.assertEqual(row.pop('info_status'), int(name in ('info_unavailable', 'unavailable')))
            if name in previous:
                self.assertEqual(row, previous[name])
            self.assertEqual(row['lower_call'], name != 'unavailable')
            self.assertEqual([row['count'], row['status'], row['inner_return']],
                             [0, 0, 1] if accepted else [1, 1, 0])
            self.assertEqual(row['event'], '0x10002')
            self.assertEqual(row['media_reply'], '0x80000a')
            self.assertEqual(row['last'], self.data['ordinary']['clips'][0]['last'])
            self.assertEqual(row['callbacks'], ['0x4010009'])

    def test_pending_return_does_not_cancel_the_start(self):
        data = read_json('lifecycle.json')
        self.assertFalse(data['camera_tested'])
        self.assertIsNone(data['file_durability'])
        self.assertEqual(data['extra_ticks_per_gate'], 12)
        self.assertEqual([r['return_requested_at'] for r in data['starts']],
                         [None, 'start_reply', 'movie_event', 'config_reply', 'ready', 'active_reply'])
        for row in data['starts']:
            self.assertEqual((row['sends'], row['active']), (2, 1))
            self.assertEqual(row['flags'], 2 if row['return_requested_at'] else 0)
            self.assertEqual(row['events'], self.data['ordinary']['clips'][0]['active'])

    def test_consumed_return_can_leave_an_active_clip_on_the_ordinary_route(self):
        from itertools import product
        from grlab.demand import Session
        data = read_json('cancel.json')
        self.assertFalse(data['camera_tested'] or data['queue_order_measured']
                         or data['new_record_command'])
        self.assertEqual((data['quiet_updates'], data['max_updates_after_inputs']), (3, 4))
        stages = ('start_reply', 'movie_event', 'config_reply', 'ready', 'active_reply')
        notices = self.data['ordinary']['clips'][0]['active']
        for stage, row in zip(stages, data['returns'], strict=True):
            self.assertEqual(row['gate'], stage)
            self.assertEqual(row['changes'], [[1, 576], [2, 576], [0, 64]])
            phase = int(stage in ('ready', 'active_reply'))
            returned = dict(selector=6, map_id=4, movie=0, change=0, flags=64,
                            pending=0, phase=phase, active=0, movie_event=0)
            self.assertEqual(row['returned'], returned)
            delivery = (None,) if stage == 'movie_event' else (False, True)
            inputs = product((False, True), (False, True), delivery)
            for (mode, event, deliver), case in zip(inputs, row['cases'], strict=True):
                self.assertEqual((case['mode'], case['event'], case['deliver']), (mode, event, deliver))
                progress = event and deliver is not False
                active = progress and stage == 'active_reply'
                expected = dict(returned, movie_event=int(event))
                if mode:
                    expected.update(selector=1, map_id=3, movie=1)
                if active:
                    expected.update(flags=0, active=1)
                if progress and stage == 'config_reply':
                    expected['phase'] = 1
                self.assertEqual(case['final'], expected)
                self.assertEqual(case['callbacks'], notices if active else [])
                first = stage in ('start_reply', 'movie_event')
                code = '0x4b441002' if first else '0x4b441003'
                self.assertEqual(case['sent'], [code] if progress and not active else [])
                elapsed = 3 if stage == 'config_reply' else 1
                self.assertEqual(case['updates'], elapsed if progress else 4)
                # Even a supplied positive cancellation must not admit these states.
                s = Session()
                self.assertTrue(s.stop(s.press()))
                self.assertTrue(s.completion(1, 'cancelled', success=True))
                self.assertFalse(s.view_confirmed(1, safe=True, start_quiet=True,
                                                  resources_released=True, **case['final']))
                self.assertIsNone(s.press())
                if active:
                    self.assertEqual(s.state, 'blocked')

    def test_group_boundaries_and_drain_conditions(self):
        data = read_json('lifecycle.json')
        self.assertTrue(data['omitted_helper_returns_match'])
        for n, row in zip(range(1, 13), data['groups'], strict=True):
            self.assertEqual(row, dict(remaining=n, helper_at=[5] if n >= 7 else [],
                                       signal=1, ready=True))
        for mask, row in zip(range(8), data['drain'], strict=True):
            self.assertEqual((row['mask'], row['ready'], row['after_clear']), (mask, not mask, True))
            self.assertEqual(row.get('retry_argument'), 64 if mask else None)
        self.assertIsNone(data['allocator_can_return_null'])
        binding = dict(selector=2, method_offset=8, direct_return=True)
        self.assertEqual(data['allocation'], [
            dict(null_request=1, sizes=[12], pc='0x534ffdd0', rejected='Unexpected store 0x0', **binding),
            dict(null_request=2, sizes=[12, 108], pc='0x536ba6e8', rejected='Unexpected store 0x10', **binding)])

    def test_crossed_media_results_with_identical_stop_callback(self):
        from itertools import product
        from grlab.demand import Session
        from grlab.spool import Receipt
        data = read_json('lifecycle.json')
        self.assertEqual(data['input_order'], ['first_accepted', 'available', 'accepted', 'info_available'])
        rec = read_json('baseline.json')['liveview']['rows'][3]
        for flags, row in zip(product((False, True), repeat=4), data['replies'], strict=True):
            first, available, accepted, info = flags
            self.assertEqual(row['inputs'], list(flags))
            self.assertEqual(row['lower_call'], available)
            self.assertEqual(row['statuses'], [int(not ok) for ok in
                             (first, available and accepted, available and info)])
            self.assertEqual(row['inner'], int(available and accepted))
            self.assertEqual(row['callbacks'], ['0x4010009'])
            s = Session()
            self.assertTrue(s.ready(s.press(), 1, rec))
            self.assertTrue(s.stop(1))
            self.assertTrue(s.output_closed(1, flushed=True, closed=True, receipt=Receipt()))
            for code, status in zip(Session.FINISH, (0, *row['statuses'], 0, 0), strict=True):
                s.completion(1, code, success=status == 0)
            self.assertEqual(s.view_confirmed(1, selector=6, map_id=4, flags=0, change=0, safe=True,
                             movie=0, pending=0, phase=0, active=0, movie_event=0,
                             start_quiet=True, resources_released=True),
                             all(flags))
            self.assertEqual(s.press(), 2 if all(flags) else None)

    def test_service_status_reaches_both_allocation_controls(self):
        data = read_json('pool.json')
        self.assertFalse(data['camera_tested'] or data['rtos_executed'])
        self.assertIsNone(data['failure_reachable'])
        self.assertIsNone(data['available_bytes'])
        self.assertEqual(data['method'], '0x536afe18')
        self.assertEqual(data['setup'], [
            dict(create_result=n, registered=n > 0, descriptor_bytes=16777200)
            for n in (-1, 0, 1)])
        expected = [dict(size=size, service_bytes=count, service_result=0, returned_null=False)
                    for size, count in ((12, 56), (108, 152))]
        self.assertEqual(data['successful'], expected)
        controls = read_json('lifecycle.json')['allocation']
        for i, row in zip(range(4), data['faults'], strict=True):
            pos = i//2
            failed = dict(expected[pos], service_result=(-1, 1)[i%2], returned_null=True)
            self.assertEqual(row, dict(controls[pos], requests=[*expected[:pos], failed]))

    def test_empty_allocation_list_cannot_prove_release(self):
        data = read_json('pool.json')
        self.assertEqual(data['damaged'],
                         dict(diagnostic='0x536af828', released_before_diagnostic=False))
        pairs = []
        for first, second in ((12, 108), (108, 12)):
            for rc in (0, -1, 1):
                pairs.append([dict(size=first, listed_before_service=1, service_result=0, check=1),
                              dict(size=second, listed_before_service=0, service_result=rc,
                                   check=int(not rc))])
        self.assertEqual(data['releases'], pairs)

    @unittest.skipUnless(III.exists() and IV.exists(), 'Owner archives required')
    def test_ram_replay(self):
        u = View(inspect(III, GR3X)[0], 'IIIx')
        v = View(inspect(IV, GR4)[0], 'IV')
        self.assertEqual(restart(u, v), self.data)
        self.assertEqual(contents(u), read_json('contents-bound.json'))
