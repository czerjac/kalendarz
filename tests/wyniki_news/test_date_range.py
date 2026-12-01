import unittest
from datetime import date
from wyniki_news.build import overlaps_date_range, weekly_window, auto_fetch_due

class DateRangeTests(unittest.TestCase):
    def test_overlap_includes_spanning_tournament(self):
        item={'data_od':'2026-09-04','data_do':'2026-09-06'}
        self.assertTrue(overlaps_date_range(item,date(2026,9,5),date(2026,9,6)))
    def test_non_overlap_is_excluded(self):
        item={'data_od':'2026-08-29','data_do':'2026-08-30'}
        self.assertFalse(overlaps_date_range(item,date(2026,9,5),date(2026,9,6)))

    def test_monday_tuesday_and_wednesday_use_same_week(self):
        expected=(date(2026, 11, 30), date(2026, 11, 23), date(2026, 11, 29))
        self.assertEqual(weekly_window(date(2026, 11, 30)), expected)
        self.assertEqual(weekly_window(date(2026, 12, 1)), expected)
        self.assertEqual(weekly_window(date(2026, 12, 2)), expected)

    def test_failed_or_incomplete_events_are_retried_for_21_days(self):
        old={'url':'https://example.test/1','data_od':'2026-11-18','data_do':'2026-11-18'}
        today=date(2026, 12, 1)
        self.assertTrue(auto_fetch_due(old, {}, today))
        self.assertTrue(auto_fetch_due(old, {old['url']:{'ready':False}}, today))
        self.assertFalse(auto_fetch_due(old, {old['url']:{'ready':True}}, today))
        older=dict(old, data_do='2026-11-08')
        self.assertFalse(auto_fetch_due(older, {}, today))
        current=dict(old, data_do='2026-11-29')
        self.assertTrue(auto_fetch_due(current, {old['url']:{'ready':True}}, today))

if __name__=='__main__': unittest.main()
