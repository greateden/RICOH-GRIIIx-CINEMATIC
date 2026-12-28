"""Three separate views of queued, transferred and outstanding service work."""
import unittest

from run import read_json


class OwnershipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_json('ownership.json')
        cls.ordinary = cls.data['ordinary']

    def test_pending_work_crosses_media_wait(self):
        self.assertFalse(self.data['camera_tested'] or self.data['rtos_executed'])
        self.assertIsNone(self.data['reclaimed'])
        self.assertIsNone(self.data['free_bytes'])
        for case in (self.ordinary, self.data['failed_growth']):
            self.assertEqual(case['request_sizes'][:6], [12, 108, 20, 136, 48, 4])
            self.assertEqual(case['request_sizes'].count(48), 12)
            self.assertEqual(case['before_gate'], dict(queue=1, listed=18, unconfirmed=18,
                             current=None, counts=[0, 0], busy=0))
            self.assertEqual(case['before_gate'], case['after_media'])
            self.assertEqual(case['gate'], dict(ready=True))
        other = self.ordinary['separate_dequeue']
        self.assertEqual(other['releases'], [22, 1])
        self.assertEqual(other['state'], dict(queue=0, listed=16, unconfirmed=16, current=2,
                         counts=[0, 1], busy=0))
        self.assertEqual(other['gate'], dict(ready=False, retry_argument=64))

    def test_stop_order_and_failed_release(self):
        case = self.ordinary
        self.assertEqual(case['growth_releases'], [6, 8, 10, 13])
        order = case['records'] + [18, 2, 22, 1, 3, 4]
        self.assertEqual(sorted(order+case['growth_releases']), list(range(1, 23)))
        for row, failed, queued, listed in zip(case['stop'], (None, 2, 1, 4), (0, 1, 0, 0),
                                               (0, 4, 2, 0), strict=True):
            self.assertEqual(row['failed_release'], failed)
            self.assertEqual(row['attempts'], order[:len(order)-listed])
            self.assertEqual(row['unresolved'], sorted(order[order.index(failed):]) if failed else [])
            self.assertEqual(row['state'], dict(queue=queued, listed=listed,
                             unconfirmed=listed+int(bool(failed)), current=None, counts=[1, 0], busy=0))
            self.assertEqual(row['reached_notice'], failed is None)
            self.assertEqual(row['callbacks'], [] if failed else ['0x4010009'])

    def test_failed_growth_leaves_first_record_listed_after_notice(self):
        case = self.data['failed_growth']
        self.assertEqual(case['failed_request'], 6)
        self.assertEqual(case['request_sizes'][6:8], [48, 4])
        self.assertEqual(len(case['records']), 11)
        self.assertNotIn(5, case['records'])
        row, = case['stop']
        self.assertEqual(row['attempts'], case['records']+[20, 2, 23, 1, 3, 4])
        self.assertEqual(row['unresolved'], [5])
        self.assertEqual((row['state']['queue'], row['state']['listed']), (0, 1))
        self.assertEqual(row['callbacks'], ['0x4010009'])
