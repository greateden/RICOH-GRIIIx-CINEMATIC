"""Claim limits for the two-clip file and writer replay."""
import unittest

from run import read_json


class FileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_json('files.json')
        cls.controls = cls.data['controls']

    def test_descriptor_and_writer_slots(self):
        self.assertFalse(self.data['camera_tested'] or self.data['storage_executed']
                         or self.data['writer_cleanup_in_clips'])
        self.assertIsNone(self.data['flush_confirmed'])
        self.assertIsNone(self.data['file_durability'])
        for n, clip in zip((17, 18), self.data['clips'], strict=True):
            self.assertEqual(clip['create'], dict(supplied_id=n, descriptor=n, count=1,
                             slot=n-16, writer_id=n))
            self.assertEqual(clip['close'], dict(writer_slot_id=n, queued_id=n, lower_ids=[n, n],
                             metadata_ids=[n, n], statuses=[0, 0, 0], count=0, waits=[524288, 2, 32],
                             media_reply='0x80000a', last=['0x4010009']))
        self.assertEqual(self.controls['create_failure'], dict(supplied_id=None, descriptor=0, count=0))
        self.assertEqual(self.controls['full_table'], dict(supplied_id=18, descriptor=18, count=1,
                         slot=0, writer_id=None))

    def test_no_unique_correspondence_even_with_zero_statuses(self):
        normal = self.data['clips'][1]['close']
        self.assertEqual(self.controls['stale_after_enqueue'],
                         dict(normal, lower_ids=[17, 17], metadata_ids=[17, 17]))
        self.assertEqual(self.controls['metadata_one'], normal)
        self.assertEqual(self.controls['writer_refused'], dict(normal, statuses=[1, 0, 0]))
        self.assertEqual(self.controls['close_refused'], dict(normal, statuses=[0, 1, 0],
                         count=1, metadata_ids=[]))
        self.assertEqual(self.controls['info_missing'], dict(normal, statuses=[0, 0, 1]))
        absent = dict(normal, lower_ids=[], metadata_ids=[], count=1)
        self.assertEqual(self.controls['unavailable'], dict(absent, statuses=[0, 1, 1]))
        self.assertEqual(self.controls['alternate'], dict(absent, writer_slot_id=None,
                         queued_id=None, statuses=[None]*3, waits=[]))

    def test_advance_before_write_and_reset_after_supplied_results(self):
        self.assertEqual(self.controls['write_prefix'],
                         [dict(supplied_size=n, before_call=n, committed=None) for n in (128, 4096)])
        self.assertEqual(self.controls['cleanup_tail'],
                         [dict(supplied_result=n, counter_before=128, slot=0, first_id=0, counter=0)
                          for n in (0, 1)])
