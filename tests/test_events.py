"""Guard the producer, consumer, service envelope and host restart boundary."""
import unittest

from grlab.demand import Session
from run import read_json


class EventTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_json('events.json')

    def test_service_argument_and_late_payload(self):
        data = self.data
        self.assertFalse(data['camera_tested'] or data['rtos_executed']
                         or data['queue_order_measured'] or data['new_record_command'])
        self.assertIsNone(data['cancellation_acknowledgement'])
        self.assertEqual(data['movie_stages'], ['0x3', '0x20', '0x24014'])
        waiting = data['without_delivery']
        self.assertEqual(waiting, dict(selector=1, map_id=3, movie=1, flags=66, pending=0,
                                       change=0, phase=1, active=0, reply_latched=0))
        for n, row in zip((1, 0), data['replies'], strict=True):
            self.assertEqual(row['send'], dict(start_result=n, service='0x30a1004', lookup=1,
                             packet='0x2c480804', argument=1-n, rate=[1001, 24000]))
            self.assertEqual(row['delivered'], dict(callbacks=['0x4010023', '0x4010024'],
                             rate=[1001, 24000], ready=1, status=1-n))
            self.assertEqual(row['before_proposal'], dict(waiting, active=1, flags=2))
            self.assertEqual(row['next_tick'], ['0x4010008'] + (['timing', '0x4bc41001'] if n else []))
            self.assertEqual(row['next_flags'], 2 if n else 386)
        self.assertEqual(data['changed_rate_at_delivery'], [1001, 12345])

    def test_retained_event_is_terminal_and_request_survives(self):
        self.assertTrue(self.data['prior_mark_matches_with_2784_set'])
        for held, row in zip((False, True), self.data['marked_before_change'], strict=True):
            self.assertEqual(row['initial_state'], 3 if held else 2)
            self.assertEqual((row['marked'], row['terminal']), (1, '0x40000000'))
            self.assertEqual(row['change_movie_bytes'], [1, 0])
            self.assertEqual(row['retained_movie'], 1 if held else None)
            self.assertEqual(row['after_reply'], dict(selector=6, map_id=4, movie=0, flags=64,
                             pending=0, change=0, phase=1, active=0, reply_latched=1))
            self.assertEqual(row['reused_old_object'], not held)
            self.assertEqual((row['first_slot_after_selection'], row['first_slot_after_tail'],
                              row['first_slot_listed']), (4, 0, False) if held else (3, 3, True))

    def test_mixed_batch_requires_two_changed_conditions(self):
        reference = self.data['marked_before_change'][0]['after_reply']
        for flag, row in zip((0, 1), self.data['change_without_prior_mark'], strict=True):
            self.assertEqual((row['before_2784'], row['after_2784']), (flag, 0))
            self.assertEqual(row['movie_and_mark'], [[1, 1-flag], [0, 1]])
            self.assertEqual(row['settled'], dict(reference, active=flag, flags=0 if flag else 64,
                                                  reply_latched=1-flag))

    def test_host_requires_acknowledgement_and_no_outstanding_start(self):
        view = dict(selector=6, map_id=4, movie=0, flags=0, pending=0, change=0, phase=0,
                    active=0, movie_event=0, safe=True, resources_released=True)
        session = Session()
        ticket = session.press()
        self.assertTrue(session.stop(ticket))
        self.assertFalse(session.completion(ticket+1, 'cancelled', success=True))
        self.assertFalse(session.view_confirmed(ticket, **view, start_quiet=True))
        self.assertTrue(session.completion(ticket, 'cancelled', success=True))
        self.assertFalse(session.view_confirmed(ticket, **view))
        for value in (None, False, 0, 1, 'yes'):
            self.assertFalse(session.view_confirmed(ticket, **view, start_quiet=value))
            self.assertIsNone(session.press())
        self.assertTrue(session.view_confirmed(ticket, **view, start_quiet=True))
        self.assertIsNone(session.ring)
        self.assertEqual(session.press(), ticket+1)
